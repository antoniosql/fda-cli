## ADDED Requirements

### Requirement: Output formats (R15)

The system SHALL summarise case outcomes and instability in the terminal, write completed
cases to `results.jsonl`, and save `results.json`, `report.md` and `junit.xml` for a completed
evaluation. The Markdown report SHALL work independently of the caller's automation.

#### Scenario: Read a local evaluation

- **WHEN** a run finishes in a terminal
- **THEN** the summary shows outcomes, unstable cases, the threshold decision and output location

#### Scenario: Answers stay out of shared reports

- **WHEN** details are off (default)
- **THEN** the Markdown report and JUnit show the failed checks without exposing answers,
  extracted numbers, judge replies or raw target errors, while JSON keeps detailed evidence

#### Scenario: Reproduce a report offline

- **WHEN** the user runs `report` on a saved result after moving or changing the baseline
- **THEN** the Markdown report preserves the original decision, warnings and reasons from
  `results.json` without loading credentials, configuration or a baseline

#### Scenario: Older results

- **WHEN** saved results do not contain a threshold decision
- **THEN** the report shows the case results and indicates that the decision is unavailable
