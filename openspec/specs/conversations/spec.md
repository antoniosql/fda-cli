# Conversations and follow-up questions

## Purpose

Check the final answer to a sequence of questions using the agent's previous
replies as context. Isolate attempts, reserve complete repetitions and keep
the transcript private. See the [usage guide](../../../docs/conversations.md).

## Requirements

### Requirement: Evaluate a follow-up in its conversation (R7)

The CLI SHALL execute a suite's ordered `turns` as previous user questions,
then ask `question` and evaluate that final response. Each attempt SHALL
have its own client-managed conversation.

#### Scenario: Conversation authoring

- **WHEN** a suite supplies `turns`
- **THEN** accept a list of nonblank strings, preserving order and wording. Reject invalid turns and a blank final question with file, line and field before authentication. An empty or omitted list keeps single-question behaviour.
- **AND** distinguish entire question sequences in consistency groups. Keep R45 identity plans restricted to single questions.

#### Scenario: Isolated exchanges

- **WHEN** a conversation runs, repeats or overlaps another case
- **THEN** send the first question unchanged and each subsequent question with structured, ordered pairs of prior user questions and actual cleaned agent answers from that attempt alone. Send no expected answers, assertion metadata, raw exports or transport identifiers.
- **AND** keep session reuse independent of history. Begin every attempt with empty context. A retry or R47 retrieval only continues the affected turn.

#### Scenario: Whole conversation budget

- **WHEN** allocating attempts
- **THEN** reserve `len(turns) + 1` questions per repetition in suite order. Stop allocating when the next repetition cannot fit. Never start a partial conversation or read dynamic references for unallocated cases. Keep R34 statuses and thresholds.
- **AND** count each user question started once, including a failed question. Retries, polling and judge calls are separate. One conversation occupies one concurrency slot and produces at most one final verdict per repetition.

#### Scenario: Final response and failure

- **WHEN** all previous exchanges succeeded
- **THEN** evaluate only the final answer and its latency. Pass the ordered user questions and final answer to any configured judge, withholding earlier answers. Preserve per-turn timings and task accounting separately.
- **WHEN** an earlier answer is empty or a turn fails
- **THEN** stop that conversation, record the failed position and completed exchanges privately, and run no further turns or checks for that attempt. Preserve fatal exit, cancellation, retry and cleanup semantics.

#### Scenario: Private transcript and offline replay

- **WHEN** writing or replaying results
- **THEN** retain the ordered previous questions and each attempt's cleaned previous answers, latencies and recovery counts in private JSON and JSONL. Keep the final answer in its existing field. Never store transport IDs or rendered context prompts.
- **AND** show safe counts of conversations and questions in terminal, Markdown and JUnit. Preserve the existing answer opt-in and old files. Never expose previous exchanges in shared summaries.

#### Scenario: Comparable conversations

- **WHEN** comparing runs with follow-ups
- **THEN** match the complete ordered user sequence and evaluation fingerprint. Exclude changed or missing context from regressions, pass-rate and latency comparisons and metric deltas. Keep comparable peers, absolute limits and independent repetitions. Variations in generated prior answers alone must not invalidate comparison.
