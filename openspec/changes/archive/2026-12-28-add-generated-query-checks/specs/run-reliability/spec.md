## MODIFIED Requirements

### Requirement: Actionable diagnostics (R36)

The CLI SHALL distinguish configuration, authentication, permissions, Fabric transport,
tool errors and evaluation failures without revealing credentials or raw target errors.

#### Scenario: Offline compatibility warnings

- **WHEN** a valid suite includes query checks or prior turns
- **THEN** validate explains the need for usable generated queries and the question cost of client-managed conversations without connecting, printing prompts or failing validation

#### Scenario: Actionable failure

- **WHEN** a run encounters configuration, service or evaluation problems
- **THEN** give the user safe, specific guidance and preserve established exit codes without exposing raw answers or credentials
