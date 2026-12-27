## ADDED Requirements

### Requirement: Schema validation (R1)

The system SHALL validate every suite against the published schema before sending any question.

#### Scenario: Unknown key

- **WHEN** a suite contains a key the schema does not define
- **THEN** the command exits with code 2 and reports the file, the line and the key

#### Scenario: Validation without Fabric

- **WHEN** `fda-cli validate` runs
- **THEN** all suites are validated without any call to Fabric

#### Scenario: Invalid regular expression

- **WHEN** a suite contains a `regex` string or a `regex.pattern` that Python cannot compile
- **THEN** `validate` and `run` exit with code 2 and identify the file, line and field
- **AND** neither command contacts Fabric or the judge

### Requirement: Case selection (R2)

The system SHALL filter cases by tag, severity and file.

#### Scenario: Combined filter

- **WHEN** `--tags sales --severity critical` is given
- **THEN** only cases that match both filters run

### Requirement: Import of Microsoft's format (R3)

The system SHALL convert a CSV with the columns `question` and `expected_answer` into a YAML suite.

#### Scenario: Import

- **WHEN** `fda-cli import ground_truth.csv` runs
- **THEN** a suite is written with one `llm_judge` assertion per row and unique case ids
