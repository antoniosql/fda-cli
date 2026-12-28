# Measure benchmark preparation effort (R41)

## Why

The drafting workflow already exports reviewed cases. The owner still needs a
way to record active work and compare the suites against a common control.
The [pilot design](../../add-benchmark-drafting/design.md#measure-the-owners-time)
requires coverage, quality and time to be reported together.

## What Changes

Add a local phase timer and a paired pilot report. Supply a reproducible exercise
with fictional data and mark it as synthetic in every result. Use existing
material and suite formats. Keep the independent control outside the drafts.

## Impact

No Fabric calls, models, credential lookups, baseline writes or implicit approvals.
This change implements the measurement tools. A timed study with data owners
remains a separate acceptance task in the original drafting change.
