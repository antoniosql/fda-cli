# Change: Enforce application identity in service principal mode

## Why

The lab checks require independent caller identities. Some Azure Identity versions
accept username and password credentials through the environment provider. A silent
change of identity would invalidate the comparison.

## What Changes

- Require an application secret or certificate when selecting `service_principal`.
- Fail before opening MCP if those settings are absent. Keep `cli` and `default` unchanged.

## Impact

Only explicit application authentication is affected. Secrets stay in the environment.
