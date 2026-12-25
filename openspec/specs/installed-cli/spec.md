# Installed CLI

## Purpose

Let users [install the CLI](../../../README.md#install) once and run it from their
terminal with shell variables or an explicitly selected environment file.

## Requirements

### Requirement: Direct CLI use (R31)

A standard Python installation of the package SHALL expose the `fda-cli` console script.
Users SHALL be able to run the CLI outside a checkout, with no development tools installed.

#### Scenario: Installed command

- **WHEN** an installed user invokes `fda-cli --version` and validates a suite from another directory
- **THEN** both commands succeed without an environment manager or a network request

#### Scenario: Explicit settings

- **WHEN** the user supplies `--env-file` with a configuration command
- **THEN** load the selected file for this invocation only, preserve existing environment variables and keep credentials out of diagnostics
- **AND** an unreadable file returns 2, and omitting the option never loads a file implicitly
