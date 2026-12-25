# Change: Use an independent model for evaluation

## Why

The published agent and the model that grades its answers can run on different
infrastructure. A reviewer should also be able to calibrate a local model without
any Fabric account.

## What Changes

- Define a provider-neutral judge connection (R29) shared by the binary check, refusal
  fallback, G-Eval and factual correctness in both evaluation and calibration.
- Use the exact configured URL and model identifier. Support Chat Completions and
  native Ollama chat, optional bearer authentication and optional generation settings.
- Isolate Fabric credentials, preserve offline checks, and compare the effective judge
  settings even for binary-only runs.

## Impact

Existing suites are unchanged. Early judge configurations need the full request URL
and `judge.model`. Historical result files remain readable. The first run with the
new judge needs a reviewed reference before relative thresholds apply. Live validation
of real agents and judges remains in the core and evaluation checklists.
