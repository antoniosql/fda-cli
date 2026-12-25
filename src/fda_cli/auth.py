"""Fabric credentials only. Tokens are never logged or written to results."""

from __future__ import annotations

from typing import Any

FABRIC_SCOPE = "https://api.fabric.microsoft.com/.default"


def make_credential(method: str) -> Any:
    """Return a sync azure-identity credential.

    - default: DefaultAzureCredential (env vars, workload identity, Azure CLI, ...)
    - cli: AzureCliCredential (current Azure CLI session)
    - service_principal: EnvironmentCredential (AZURE_CLIENT_ID, AZURE_TENANT_ID, secret/cert)
    """
    from azure import identity

    if method == "cli":
        return identity.AzureCliCredential()
    if method == "service_principal":
        return identity.EnvironmentCredential()
    return identity.DefaultAzureCredential(exclude_interactive_browser_credential=True)
