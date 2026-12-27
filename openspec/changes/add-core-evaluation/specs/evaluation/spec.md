## ADDED Requirements

### Requirement: Deterministic assertions (R9)

The system SHALL evaluate `numeric`, `contains`, `not_contains`, `regex`, `refusal` and
`max_latency_s` without calling any LLM, except the `refusal` judge fallback when no pattern matches.

#### Scenario: Number formats

- **WHEN** the answer says "19.968.887,95 €", the expected value is 19968887.95 and the relative
  tolerance is 0.001
- **THEN** the assertion passes, because es-ES and en-US formats are normalised

#### Scenario: All assertions must pass

- **WHEN** a case has two assertions and one of them fails
- **THEN** the attempt fails

### Requirement: LLM judge (R10)

The system SHALL evaluate `llm_judge` with the configured model and independent connection
(R29). Use a prompt compatible with Microsoft's `critic_prompt`, containing `{query}`,
`{expected_answer}` and `{actual_answer}`.

#### Scenario: Ambiguous judge

- **WHEN** the judge output cannot be interpreted
- **THEN** the case has no verdict (`unclear`, like Microsoft's summary) and counts neither as
  pass nor as fail

#### Scenario: Invalid custom prompt

- **WHEN** a custom judge prompt lacks one of the three placeholders
- **THEN** the configuration is rejected
- **AND** for a suite's `llm_judge.prompt`, `validate` and `run` exit with code 2 before
  contacting Fabric or the judge and report the file, line, field and missing placeholders
