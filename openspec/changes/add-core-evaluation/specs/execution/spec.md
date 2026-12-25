## ADDED Requirements

### Requirement: Remote target over MCP (R4)

The system SHALL send each question to the published agent's MCP endpoint with a Fabric token
obtained through azure-identity.

#### Scenario: Unpublished agent

- **WHEN** the endpoint answers that the agent is not published
- **THEN** the run stops with exit code 3 and the message asks to publish the agent

#### Scenario: Expired token

- **WHEN** the token expires during a run
- **THEN** it is renewed and the question is retried once

### Requirement: Repetitions and stability (R5)

The system SHALL run each case `repeat` times and aggregate the attempts with its policy
(`all`, `majority` or `any`).

#### Scenario: Unstable case

- **WHEN** a case with `repeat: 3` and policy `majority` passes 2 of 3 times
- **THEN** the case passes, is flagged as unstable and appears in the report

### Requirement: Concurrency, retries and budget (R6)

The system SHALL limit concurrency (2 by default), retry transient errors with exponential
backoff and stop at `max_questions`.

#### Scenario: Throttling

- **WHEN** Fabric answers HTTP 429 with `Retry-After`
- **THEN** the runner waits that long before retrying

#### Scenario: Budget exhausted

- **WHEN** `max_questions` is reached
- **THEN** the remaining cases are marked as not run and the run exits with code 1
