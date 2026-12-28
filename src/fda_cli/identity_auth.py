"""Isolated, explicit credentials for a reviewed identity comparison (R45)."""

from __future__ import annotations

import json
import logging
import os
import shutil
import subprocess
import time
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from dataclasses import dataclass, field
from pathlib import Path
from threading import get_ident
from typing import TYPE_CHECKING, Any
from uuid import UUID

from azure.core.credentials import AccessToken

from fda_cli.auth import FABRIC_SCOPE
from fda_cli.fabric.rest_references import _KUSTO, _POWER_BI
from fda_cli.fabric.sql_reference import _SQL_SCOPE
from fda_cli.metrics import fingerprint

if TYPE_CHECKING:
    from fda_cli.identity_plan import IdentityPlan


class IdentityAuthError(Exception):
    """Only fixed messages may cross the authentication boundary."""


@contextmanager
def _private_auth() -> Iterator[None]:
    # Azure Identity can log the original provider exception even if we redact it.
    thread = get_ident()
    loggers = [
        logging.getLogger("azure.identity._internal.get_token_mixin"),
        logging.getLogger("azure.identity._internal.decorators"),
    ]

    def other_thread(record: logging.LogRecord) -> bool:
        return record.thread != thread

    for logger in loggers:
        logger.addFilter(other_thread)
    try:
        yield
    finally:
        for logger in loggers:
            logger.removeFilter(other_thread)


class _Credential:
    def __init__(self, provider: Any) -> None:
        self._provider = provider

    def get_token(self, scope: str) -> AccessToken:
        try:
            if scope not in {FABRIC_SCOPE, _SQL_SCOPE, _POWER_BI, _KUSTO}:
                raise ValueError
            with _private_auth():
                token = self._provider.get_token(scope)
            if not isinstance(token.token, str) or not token.token.strip():
                raise ValueError
            if token.expires_on <= time.time():
                raise ValueError
            return AccessToken(token.token, token.expires_on)
        except Exception:
            raise IdentityAuthError(
                "Cannot acquire a token. Check the selected account and credentials."
            ) from None

    def close(self) -> None:
        if close := getattr(self._provider, "close", None):
            with suppress(Exception):
                close()


@dataclass(frozen=True)
class BoundCredential:
    principal_hash: str
    credential: _Credential = field(repr=False)

    def close(self) -> None:
        self.credential.close()


class _CliUser:
    """Select a login in a child process. Do not edit the caller's active Azure profile."""

    def __init__(self, directory: Path) -> None:
        self._directory = directory
        executable = shutil.which("az.cmd") if os.name == "nt" else None
        executable = executable or shutil.which("az")
        if not executable:
            raise ValueError
        self._az = executable
        self._tenant, self.principal_hash = self._account()

    def _account_command(self, *args: str) -> dict[str, Any]:
        # A CLI login never needs the other profiles' application credentials.
        env = {
            k: v
            for k, v in os.environ.items()
            if not k.upper().startswith("AZURE_") and "_AZURE_" not in k.upper()
        }
        env.update(AZURE_CONFIG_DIR=str(self._directory), AZURE_CORE_NO_COLOR="true")
        response = subprocess.run(
            [self._az, "account", *args, "--output", "json", "--only-show-errors"],
            env=env,
            cwd=os.environ["SYSTEMROOT"] if os.name == "nt" else "/",
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=30,
            check=True,
        )
        data = json.loads(response.stdout)
        if not isinstance(data, dict):
            raise ValueError
        return data

    def _account(self) -> tuple[str, str]:
        account = self._account_command("show")
        tenant = str(UUID(account["tenantId"]))
        user = account["user"]
        name = user["name"].strip().casefold()
        if not name or user["type"].casefold() != "user":
            raise ValueError
        return tenant, fingerprint(["cli", tenant, name])

    def get_token(self, scope: str) -> AccessToken:
        # Recheck both sides of acquisition, including every MCP session renewal.
        binding = self._tenant, self.principal_hash
        if self._account() != binding:
            raise ValueError
        data = self._account_command("get-access-token", "--scope", scope, "--tenant", self._tenant)
        if self._account() != binding or str(UUID(data["tenant"])) != self._tenant:
            raise ValueError
        return AccessToken(data["accessToken"], int(data["expires_on"]))


def _identifier(value: str) -> str:
    """Canonicalise GUID spellings while preserving named tenant domains."""
    try:
        return str(UUID(value))
    except ValueError:
        return value.casefold()


def _application(prefix: str, applications: set[str]) -> BoundCredential:
    from azure import identity

    key = prefix + "_AZURE_"
    tenant = os.environ[key + "TENANT_ID"].strip()
    client = os.environ[key + "CLIENT_ID"].strip()
    secret = os.environ.get(key + "CLIENT_SECRET", "")
    certificate = os.environ.get(key + "CLIENT_CERTIFICATE_PATH", "").strip()
    if not (tenant and client and (secret.strip() or certificate)):
        raise ValueError
    # A tenant domain and its directory GUID can refer to the same principal.
    # Require unique client IDs for the whole plan, independently of tenant spelling.
    client_key = _identifier(client)
    if client_key in applications:
        raise ValueError
    applications.add(client_key)
    principal = fingerprint(["service_principal", _identifier(tenant), client_key])
    if secret.strip():
        provider = identity.ClientSecretCredential(
            tenant_id=tenant, client_id=client, client_secret=secret
        )
        return BoundCredential(principal, _Credential(provider))
    chain = os.environ.get(key + "CLIENT_SEND_CERTIFICATE_CHAIN", "").strip().lower()
    cert = identity.CertificateCredential(
        tenant_id=tenant,
        client_id=client,
        certificate_path=certificate,
        password=os.environ.get(key + "CLIENT_CERTIFICATE_PASSWORD"),
        send_certificate_chain=chain in {"1", "true", "yes"},
    )
    return BoundCredential(principal, _Credential(cert))


def resolve_credentials(plan: IdentityPlan) -> dict[str, BoundCredential]:
    """Resolve all profiles and reject duplicate principals before any source reads."""
    bound: dict[str, BoundCredential] = {}
    directories: set[Path] = set()
    principals: set[str] = set()
    applications: set[str] = set()
    try:
        for name, profile in plan.profiles.items():
            auth = profile.auth
            if auth.method == "cli":
                value = os.environ[auth.config_dir_env]
                if not value.strip():
                    raise ValueError
                directory = Path(value).resolve(strict=True)
                if not directory.is_dir() or directory in directories:
                    raise ValueError
                directories.add(directory)
                user = _CliUser(directory)
                bound[name] = BoundCredential(user.principal_hash, _Credential(user))
            elif auth.method == "service_principal":
                bound[name] = _application(auth.prefix, applications)
            else:
                raise ValueError
            principal = bound[name].principal_hash
            if principal in principals:
                raise ValueError
            principals.add(principal)
        return bound
    except Exception:
        for item in bound.values():
            item.close()
        raise IdentityAuthError(
            "Cannot resolve distinct identities. Check each signed-in CLI directory "
            "or prefixed application credential."
        ) from None
