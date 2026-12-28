"""Use only synthetic profiles and mocked sign-in state for R45."""

import json
import logging
import os
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from azure import identity
from azure.core.credentials import AccessToken

from fda_cli.auth import FABRIC_SCOPE
from fda_cli.identity_auth import IdentityAuthError, resolve_credentials
from fda_cli.identity_plan import IdentityPlan

TENANT = "12345678-9999-4abc-8765-123456789abc"
EXPIRES = 4_102_444_800
USER_A = {"method": "cli", "config_dir_env": "FDA_FIRST_DIR"}
USER_B = {"method": "cli", "config_dir_env": "FDA_SECOND_DIR"}
APP_A = {"method": "service_principal", "prefix": "FIRST"}
APP_B = {"method": "service_principal", "prefix": "SECOND"}


def plan(first, second):
    return IdentityPlan.model_validate(
        {
            "version": 1,
            "environment": "lab",
            "snapshot": "demo",
            "cases": ["orders"],
            "control": {
                "language": "sql",
                "server": "test.datawarehouse.fabric.microsoft.com",
                "database": "Demo",
                "scope": {"metric": "orders"},
                "query": "SELECT COUNT(*) FROM dbo.Orders",
            },
            "profiles": {
                "a": {"agent": "sales", "visibility": "all", "visible_rows": 19, "auth": first},
                "b": {"agent": "spain", "visibility": "local", "visible_rows": 9, "auth": second},
            },
        }
    )


@pytest.fixture(autouse=True)
def isolate(monkeypatch, tmp_path):
    def forbidden(*args, **kwargs):
        pytest.fail("unexpected provider or subprocess")

    for kind in (
        "DefaultAzureCredential",
        "AzureCliCredential",
        "EnvironmentCredential",
        "ClientSecretCredential",
        "CertificateCredential",
    ):
        monkeypatch.setattr(identity, kind, forbidden)
    monkeypatch.setattr("fda_cli.identity_auth.shutil.which", lambda name: "az")
    monkeypatch.setattr("fda_cli.identity_auth.subprocess.run", forbidden)
    monkeypatch.setenv("AZURE_CONFIG_DIR", "ambient")
    monkeypatch.setenv("AZURE_CLIENT_SECRET", "PRIVATE ambient")
    for prefix in ("FIRST", "SECOND"):
        folder = tmp_path / prefix
        folder.mkdir()
        monkeypatch.setenv(f"FDA_{prefix}_DIR", str(folder))
        monkeypatch.setenv(f"{prefix}_AZURE_TENANT_ID", TENANT)
        monkeypatch.setenv(f"{prefix}_AZURE_CLIENT_ID", f"PRIVATE-{prefix}")
        monkeypatch.setenv(f"{prefix}_AZURE_CLIENT_SECRET", f"PRIVATE-secret-{prefix}")
        monkeypatch.delenv(f"{prefix}_AZURE_CLIENT_CERTIFICATE_PATH", raising=False)


@pytest.fixture
def cli(monkeypatch):
    state = SimpleNamespace(
        users={
            "FIRST": "PRIVATE-first@example.invalid",
            "SECOND": "PRIVATE-second@example.invalid",
        },
        kind="user",
        calls=[],
        token={"tenant": TENANT, "accessToken": "PRIVATE-token", "expires_on": EXPIRES},
        switch=False,
    )

    def execute(args, **kwargs):
        assert not kwargs.get("shell")
        assert os.environ["AZURE_CONFIG_DIR"] == "ambient"
        assert args[:2] == ["az", "account"]
        env = kwargs["env"]
        assert not any(key.endswith("AZURE_CLIENT_SECRET") for key in env)
        directory = Path(env["AZURE_CONFIG_DIR"]).name
        state.calls.append((directory, args[2]))
        if args[2] == "show":
            data = {
                "tenantId": TENANT,
                "user": {"type": state.kind, "name": state.users[directory]},
            }
        else:
            assert args[2] == "get-access-token" and args[3] == "--scope"
            assert args[5:7] == ["--tenant", TENANT]
            if state.switch:
                state.users[directory] = "PRIVATE-switched"
            data = state.token
        return SimpleNamespace(stdout=json.dumps(data).encode())

    monkeypatch.setattr("fda_cli.identity_auth.subprocess.run", execute)
    return state


def test_independent_accounts_and_renewal(cli):
    # R45 scenario: Independent credentials and renewal
    before = dict(os.environ)
    profiles = resolve_credentials(plan(USER_A, USER_B))
    a, b = profiles.values()
    assert a.principal_hash != b.principal_hash
    assert "PRIVATE" not in repr(profiles)
    assert cli.calls == [("FIRST", "show"), ("SECOND", "show")]
    for scope in (
        "https://database.windows.net/.default",
        "https://analysis.windows.net/powerbi/api/.default",
        "https://kusto.kusto.windows.net/.default",
        FABRIC_SCOPE,
    ):
        token = a.credential.get_token(scope)
        assert token == AccessToken("PRIVATE-token", EXPIRES)
    cli.token["accessToken"] = "PRIVATE-renewed"
    assert a.credential.get_token(FABRIC_SCOPE).token == "PRIVATE-renewed"
    assert b.credential.get_token(FABRIC_SCOPE).token == "PRIVATE-renewed"
    assert cli.calls[-3:] == [("SECOND", op) for op in ("show", "get-access-token", "show")]
    assert resolve_credentials(plan(USER_B, USER_A))["b"].principal_hash == a.principal_hash
    a.close()
    b.close()
    assert dict(os.environ) == before


@pytest.mark.parametrize("problem", ["duplicate", "folder", "absent", "app", "blank"])
def test_reject_unresolved_cli_profiles(cli, monkeypatch, problem):
    # R45 scenario: Independent credentials and renewal
    if problem == "duplicate":
        cli.users["SECOND"] = cli.users["FIRST"].upper()
    elif problem == "folder":
        monkeypatch.setenv("FDA_SECOND_DIR", os.environ["FDA_FIRST_DIR"])
    elif problem == "absent":
        monkeypatch.delenv("FDA_SECOND_DIR")
    elif problem == "blank":
        monkeypatch.setenv("FDA_SECOND_DIR", "   ")
    else:
        cli.kind = "servicePrincipal"
    with pytest.raises(IdentityAuthError, match="distinct") as error:
        resolve_credentials(plan(USER_A, USER_B))
    assert "PRIVATE" not in str(error.value)
    assert not any(op == "get-access-token" for _, op in cli.calls)


@pytest.mark.parametrize("problem", ["before", "during", "tenant", "empty", "expired", "scope"])
def test_fail_closed_on_renewal(cli, problem):
    # R45 scenario: Independent credentials and renewal
    credential = resolve_credentials(plan(USER_A, USER_B))["a"].credential
    credential.get_token(FABRIC_SCOPE)
    scope = FABRIC_SCOPE
    if problem == "before":
        cli.users["FIRST"] = "PRIVATE-replaced"
    elif problem == "during":
        cli.switch = True
    elif problem == "tenant":
        cli.token["tenant"] = "99999999-9999-4abc-8765-123456789abc"
    elif problem == "empty":
        cli.token["accessToken"] = " "
    elif problem == "expired":
        cli.token["expires_on"] = 1
    else:
        scope = "https://invalid.example/.default"
    with pytest.raises(IdentityAuthError) as error:
        credential.get_token(scope)
    assert "PRIVATE" not in str(error.value)
    if problem in {"before", "scope"}:
        assert cli.calls.count(("FIRST", "get-access-token")) == 1


def test_prefixed_application_credentials(monkeypatch):
    # R45 scenario: Independent credentials and renewal
    monkeypatch.delenv("SECOND_AZURE_CLIENT_SECRET")
    monkeypatch.setenv("SECOND_AZURE_CLIENT_CERTIFICATE_PATH", "PRIVATE.pem")
    monkeypatch.setenv("SECOND_AZURE_CLIENT_CERTIFICATE_PASSWORD", "PRIVATE-pw")
    monkeypatch.setenv("SECOND_AZURE_CLIENT_SEND_CERTIFICATE_CHAIN", "true")
    secret, certificate = Mock(), Mock()
    monkeypatch.setattr(identity, "ClientSecretCredential", secret)
    monkeypatch.setattr(identity, "CertificateCredential", certificate)
    a, b = resolve_credentials(plan(APP_A, APP_B)).values()
    secret.assert_called_once_with(
        tenant_id=TENANT, client_id="PRIVATE-FIRST", client_secret="PRIVATE-secret-FIRST"
    )
    certificate.assert_called_once_with(
        tenant_id=TENANT,
        client_id="PRIVATE-SECOND",
        certificate_path="PRIVATE.pem",
        password="PRIVATE-pw",
        send_certificate_chain=True,
    )
    for credential, provider in ((a, secret), (b, certificate)):
        provider.return_value.get_token.return_value = AccessToken("PRIVATE", EXPIRES)
        assert credential.credential.get_token(FABRIC_SCOPE).token == "PRIVATE"
        provider.return_value.get_token.assert_called_once_with(FABRIC_SCOPE)
        credential.close()
        provider.return_value.close.assert_called_once()


@pytest.mark.parametrize("problem", ["duplicate", "alias", "missing", "provider"])
def test_reject_duplicate_and_unavailable_applications(monkeypatch, problem):
    # R45 scenario: Independent credentials and renewal
    a, b = Mock(), Mock()
    if problem == "duplicate":
        monkeypatch.setenv("SECOND_AZURE_CLIENT_ID", "private-FIRST")
    elif problem == "alias":
        client = "abcdef01-2222-4abc-8765-123456789abc"
        monkeypatch.setenv("FIRST_AZURE_CLIENT_ID", client)
        monkeypatch.setenv("SECOND_AZURE_CLIENT_ID", client.upper().replace("-", ""))
        monkeypatch.setenv("SECOND_AZURE_TENANT_ID", "synthetic.onmicrosoft.com")
    elif problem == "missing":
        monkeypatch.delenv("SECOND_AZURE_CLIENT_SECRET")
    else:
        b = ValueError("PRIVATE")
    monkeypatch.setattr(identity, "ClientSecretCredential", Mock(side_effect=[a, b]))
    with pytest.raises(IdentityAuthError) as error:
        resolve_credentials(plan(APP_A, APP_B))
    assert "PRIVATE" not in str(error.value)
    a.close.assert_called_once()
    a.get_token.assert_not_called()
    if problem in {"duplicate", "alias"}:
        b.get_token.assert_not_called()
        b.close.assert_not_called()


def test_provider_diagnostics_are_private(monkeypatch, cli, capsys, caplog):
    # R45 scenario: Independent credentials and renewal
    logger = logging.getLogger("azure.identity._internal.get_token_mixin")

    def fail(scope):
        logger.warning("PRIVATE service response")
        raise ValueError("PRIVATE token error")

    provider = Mock()
    provider.get_token.side_effect = fail
    monkeypatch.setattr(identity, "ClientSecretCredential", Mock(return_value=provider))
    app = resolve_credentials(plan(APP_A, USER_B))["a"]
    with pytest.raises(IdentityAuthError) as error:
        app.credential.get_token(FABRIC_SCOPE)
    logger.warning("unrelated log")
    assert "unrelated log" in caplog.text
    out = capsys.readouterr()
    assert "PRIVATE" not in str(error.value) + out.err + out.out + caplog.text
