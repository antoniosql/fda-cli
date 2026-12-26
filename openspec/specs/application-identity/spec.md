# Application identity

## Purpose

Ensure that an evaluation requested under application credentials cannot silently
inherit a user's data access. Keep the two identities separate during renewal.

## Requirements

### Requirement: Explicit service principal identity (R38)

The CLI SHALL use only the selected application for `auth.method: service_principal`.
It SHALL keep credential values out of reports and terminal diagnostics.

#### Scenario: Application credentials

- **WHEN** tenant ID, client ID and a secret or certificate are configured
- **THEN** use the application for every call and renewal without reusing a user's token

#### Scenario: No application credentials

- **WHEN** application settings are absent or only user credentials are available
- **THEN** stop with exit 3 and explain which application settings to check without sending an MCP request
