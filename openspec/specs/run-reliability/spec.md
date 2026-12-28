# Evaluation run reliability

## Purpose

Require complete repetitions for a passing case and preserve partial evidence.
Reuse healthy MCP sessions, recover from temporary failures and explain problems
without exposing private data. Recognise common refusals locally.

## Requirements

### Requirement: Budgeted repetitions (R34)

The runner SHALL allocate complete attempts in suite order before scheduling concurrent work.
Reserve all questions in a conversation together. It SHALL keep all completed attempts and
close its target on every exit.

#### Scenario: Partial case

- **WHEN** a case receives some but fewer than its requested repetitions due to the budget
- **THEN** its status is `incomplete` for every policy, remaining cases are `not_run`, evidence shows the shortfall and the CLI exits 1
- **AND** incomplete cases cannot be counted as passes or fixes, even when no case is entirely unstarted

#### Scenario: Clean termination

- **WHEN** work finishes, raises or is cancelled
- **THEN** stop outstanding work before closing the target, skip queued calls after a fatal failure and count only actual calls

### Requirement: Run-scoped MCP transport (R35)

The target SHALL share a healthy session and discovery across concurrent questions,
keeping calls independent. Only R7 follow-ups carry earlier exchanges from the same
attempt. Resources SHALL close on exit.

#### Scenario: Concurrent independent questions

- **WHEN** questions overlap or repeat
- **THEN** initialize and discover tools once per healthy session, associate replies with their requests and close the session after the run

#### Scenario: Renew a rejected credential

- **WHEN** Fabric returns 401
- **THEN** reacquire the token, reopen the session and retry the affected operation once independently of transient retries
- **AND** another 401, a 403 or an unpublished agent stops the run with actionable diagnostics

#### Scenario: Temporary transport failures

- **WHEN** a request is throttled, times out or loses its connection
- **THEN** bound retries, respect Retry-After, recover using a healthy session and report exhausted attempts safely

### Requirement: Actionable diagnostics (R36)

The CLI SHALL distinguish configuration, authentication, permissions, Fabric transport,
tool errors and evaluation failures without revealing credentials or raw target errors.

#### Scenario: Offline compatibility warnings

- **WHEN** a valid suite includes query checks or prior turns
- **THEN** validate explains the need for usable generated queries and the question cost of client-managed conversations without connecting, printing prompts or failing validation

#### Scenario: Actionable failure

- **WHEN** a run encounters configuration, service or evaluation problems
- **THEN** give the user safe, specific guidance and preserve established exit codes without exposing raw answers or credentials

### Requirement: Local refusal recognition (R37)

The evaluator SHALL recognise common English and Spanish refusals locally,
including unavailable data and access limitations.

#### Scenario: Refusal or ordinary answer

- **WHEN** an answer clearly declines the request or contains ordinary negative facts
- **THEN** recognise the refusal, avoid matching normal zero or negative answers and retain judge fallback on unmatched expected refusals
