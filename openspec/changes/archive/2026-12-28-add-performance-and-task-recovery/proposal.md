# Measure response times and recover accepted MCP tasks (R46, R47)

## Why

The CLI stores attempt times but a user must calculate percentiles and
regressions separately. A broken connection can cause a question to execute
again even when the server already returned an identifier for the work.

## What Changes

Add latency distributions, slowest cases, compatible baseline comparisons
and optional p95 thresholds. Negotiate MCP tasks on supported tools. Keep
each accepted ID in memory during the attempt and continue retrieving the
same task after a temporary interruption. See the [tasks](tasks.md),
[performance scenarios](specs/response-performance/spec.md) and
[recovery scenarios](specs/task-recovery/spec.md).

## Impact

Use the existing target, runner, budgets and private results. Leave ordinary
MCP calls compatible. Scope recovery to the active CLI process and original
credential. Never persist IDs or issue a second tool call to resume a task.
Keep the live Fabric capability explicitly unverified until tested.
