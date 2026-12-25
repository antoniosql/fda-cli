## ADDED Requirements

### Requirement: Baseline comparison (R12)

The system SHALL compare case IDs against an optional saved run, using the file passed to
`--baseline` or the agent's baseline in the configured directory. It SHALL classify cases
as regression, fixed, still failing, still passing, unstable or new.

#### Scenario: Regression

- **WHEN** a case passed in the baseline and fails now
- **THEN** it is classified as a regression

#### Scenario: Explicit reference file

- **WHEN** a caller supplies `--baseline` and a default baseline also exists
- **THEN** the supplied file takes precedence for that run and neither file is changed

### Requirement: Evaluation thresholds (R13)

The system SHALL exit with code 1 when a configured threshold is breached. Thresholds include
critical failures, unstable critical cases, pass-rate drop and number of regressions.

#### Scenario: Pass-rate drop

- **WHEN** the baseline was at 92%, the new run gets 88% and `max_drop_pp` is 3
- **THEN** the run fails and lists the cases that got worse

#### Scenario: Judge changed

- **WHEN** the judge fingerprint differs from the baseline's
- **THEN** relative rules are skipped with a warning and only absolute rules apply

#### Scenario: First run

- **WHEN** there is no baseline
- **THEN** the CLI reports that only absolute rules apply and still enforces critical failures

### Requirement: Baseline update (R14)

The CLI SHALL save a local baseline only through `fda-cli baseline update --from <results.json>`.
The caller selects the reference run independently of Git or the execution environment.

#### Scenario: Save a reviewed run

- **WHEN** the user selects a saved result for the sales agent and runs `baseline update`
- **THEN** the CLI copies it to `sales.json` under `--dir` or the configured baseline directory,
  which defaults to `.fda-cli/baselines/` beside the config file
