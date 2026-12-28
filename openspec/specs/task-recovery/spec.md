# Recover accepted MCP tasks

## Purpose

Continue retrieving an accepted MCP task across temporary interruptions
within one question attempt. Protect server IDs and avoid duplicate execution.
See the [usage guide](../../../docs/performance-and-recovery.md#recover-an-interrupted-task).

## Requirements

### Requirement: Resume an accepted server task after interruption (R47)

The remote target SHALL support the negotiated MCP 2025-11-25 task protocol
for one question at a time per request. Never infer task IDs from answer text.

#### Scenario: Negotiated execution

- **WHEN** the server advertises `tasks.requests.tools.call` and the selected tool's `execution.taskSupport` is optional or required on MCP 2025-11-25
- **THEN** submit a task-augmented `tools/call` with the original argument. Accept a normal immediate result or a structured task. Preserve ordinary calls and R35 retries on older or unsupported endpoints. Reject contradictory required capability declarations safely.

#### Scenario: Polling and final response

- **WHEN** an accepted task is working
- **THEN** respect the poll interval, poll `tasks/get` by ID and retrieve `tasks/result` on completion. Process the final tool response through the same answer handling, CSV cleanup and assertion path. Include all task waiting and recovery time in a single attempt latency.

#### Scenario: Recover without resubmission

- **WHEN** status or result retrieval is interrupted by transient transport failure, token expiry, 401 or throttling
- **THEN** use the original endpoint and credential, renew the session when needed and continue the pending operation with the same task ID. Respect Retry-After, one credential renewal, bounded retries and one overall task deadline. Never send another `tools/call` to recover accepted work.
- **AND** a lost or malformed submission response without a trustworthy ID cannot be resumed. Never blindly repeat an ambiguous task submission.

#### Scenario: Terminal and unsafe states

- **WHEN** task status is failed, cancelled, input_required, unknown, expired, malformed, missing or for a different ID, or recovery becomes unavailable
- **THEN** stop the attempt with a sanitised error. Preserve fatal permission and authentication handling. Bound total time and propagate caller cancellation without retrying the question. Never expose IDs, status messages, tokens or provider payloads.

#### Scenario: Concurrent tasks and accounting

- **WHEN** multiple questions or repetitions overlap on a shared session
- **THEN** keep each ID and continuation independent. Drain sessions safely. Count a completed task once in the runner budget and latency distribution. Record only safe task and recovery counts in results and shared summaries. Never persist task IDs.
