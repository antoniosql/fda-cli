"""Fabric credentials only. Tokens are never logged or written to results."""

from __future__ import annotations

import os
from typing import Any

FABRIC_SCOPE = "https://api.fabric.microsoft.com/.default"


def make_credential(method: str) -> Any:
    """Return a sync azure-identity credential.

    - default: DefaultAzureCredential (env vars, workload identity, Azure CLI, ...)
    - cli: AzureCliCredential (current Azure CLI session)
    - service_principal: explicit application credentials (secret or certificate)
    """
    from azure import identity

    if method == "cli":
        return identity.AzureCliCredential()
    if method == "service_principal":
        # EnvironmentCredential can also select a user's username and password.
        tenant = os.environ.get("AZURE_TENANT_ID", "").strip()
        client = os.environ.get("AZURE_CLIENT_ID", "").strip()
        secret = os.environ.get("AZURE_CLIENT_SECRET", "")
        certificate = os.environ.get("AZURE_CLIENT_CERTIFICATE_PATH", "").strip()
        if not (tenant and client and (secret.strip() or certificate)):
            raise identity.CredentialUnavailableError(
                "Set AZURE_TENANT_ID, AZURE_CLIENT_ID and either AZURE_CLIENT_SECRET "
                "or AZURE_CLIENT_CERTIFICATE_PATH."
            )
        if secret.strip():
            return identity.ClientSecretCredential(
                tenant_id=tenant, client_id=client, client_secret=secret
            )
        chain = os.environ.get("AZURE_CLIENT_SEND_CERTIFICATE_CHAIN", "").strip().lower()
        return identity.CertificateCredential(
            tenant_id=tenant,
            client_id=client,
            certificate_path=certificate,
            password=os.environ.get("AZURE_CLIENT_CERTIFICATE_PASSWORD"),
            send_certificate_chain=chain in {"1", "true", "yes"},
        )
    return identity.DefaultAzureCredential(exclude_interactive_browser_credential=True)
