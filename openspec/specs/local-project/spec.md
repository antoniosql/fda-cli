# Local project setup

## Purpose

Give a new user a working, editable suite directly from the installed package
and preserve local files and credentials on repeated use.

## Requirements

### Requirement: Initialise a suite offline (R39)

The installed CLI SHALL provide `fda-cli init [directory]`, defaulting to the current
directory, with no network or repository dependency.

#### Scenario: First project

- **WHEN** the target is empty or lacks the generated files
- **THEN** create `.env.example`, `fda-cli.yaml` and `tests/agents/sales/core.yaml` and show how to validate and run the first check
- **AND** the project validates offline, has no secrets and needs no judge for the first evaluation

#### Scenario: Existing files

- **WHEN** a destination file already exists or a parent path conflicts
- **THEN** fail with exit 2 before creating any project files, identify the conflict and preserve existing content including `.env`

#### Scenario: Installed wheel

- **WHEN** the command runs from an installed wheel outside the source checkout
- **THEN** all three files can be created and the first suite validated using the installed CLI
