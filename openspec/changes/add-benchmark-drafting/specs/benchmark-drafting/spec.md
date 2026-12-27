## ADDED Requirements

### Requirement: Assisted benchmark drafting (R41)

The CLI SHALL draft test questions and checks from user-selected material and
require explicit data-owner approval and independent evidence before export.

#### Scenario: Draft questions from a business metric

- **WHEN** the owner supplies a KPI definition and a trusted report extract
- **THEN** propose a question, a paraphrase and a suitable check linked to the supporting evidence
- **AND** keep drafts outside runnable suites and require explicit opt-in before sending material to a model

#### Scenario: Missing or conflicting evidence

- **WHEN** the available report lacks the requested filter or contains conflicting values
- **THEN** keep the case pending until the owner supplies verified evidence or rejects it
- **AND** never use a model guess or the tested agent's answer as ground truth

#### Scenario: Recheck edited cases

- **WHEN** the owner edits an approved question, check or its supporting evidence
- **THEN** require fresh approval of that case before export

#### Scenario: Export a reviewed benchmark

- **WHEN** the owner exports a batch with approved, pending and rejected cases
- **THEN** only approved cases with verified answers enter a new, offline-valid suite with unique stable IDs
- **AND** preserve the original inputs, existing suites, agent and baselines without invoking the agent
