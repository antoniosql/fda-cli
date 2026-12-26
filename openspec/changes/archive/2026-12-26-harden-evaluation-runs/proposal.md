# Change: Reliable evaluation runs for v0.1

## Why

An evaluation can exhaust its question budget midway through a repeated case or lose
contact with Fabric. Partial evidence must remain visible and cannot earn a pass.
The CLI also needs to identify unsupported checks and actionable failures safely.

## What Changes

- Extend R4 and R6 with a shared MCP session, bounded authentication recovery,
  transport diagnostics and offline contract tests.
- Preserve partial repetitions and fail the run when the budget is insufficient.
- Warn on checks that need query traces or conversation support and refine
  local refusal detection with examples in English and Spanish.

## Impact

Existing YAML and historical result files remain readable. Budget-limited runs
can include an additional case status. Service failures keep exit code 3.
No new hosted service, deployment, dependency or CI integration is required.
