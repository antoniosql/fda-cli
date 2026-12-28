# Change: Evaluate restated figures against approved revisions

## Why

Finance can revise a quarter after a successful test. A fixed expectation can then
reject a correct answer and accept an obsolete one. A saved run alone cannot tell
which figure was approved when the question was asked.

## What Changes

For [v0.2](../../../../docs/roadmap.md#v02--advanced-evaluation), propose an optional
[versioned reference for scoped numeric checks (R40)](specs/versioned-references/spec.md).
Select the original, latest or historical figure explicitly. Report the answer verdict,
data revision and any stale expectation separately. Reserve agent regression labels
for comparable runs.

## Impact

- Start with a local history of approved figures and a frozen test dataset. Keep
  source-specific read-only adapters separate from the comparison logic.
- Extend the evidence used by R12–R15 and R24 for opted-in checks. Leave ordinary
  suites, saved baselines and the meaning of `reference_query` unchanged.
- The [design](design.md) defines the worked example and decisions. See the
  [implementation checklist](tasks.md) for verification.
