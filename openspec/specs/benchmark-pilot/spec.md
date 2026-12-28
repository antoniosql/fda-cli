# Benchmark preparation pilot

## Purpose

Measure active owner time for manual and assisted preparation. Check both
sets of submissions against independent evidence and report coverage,
accuracy and limitations with the results. See the [pilot guide](../../../docs/benchmark-pilot.md).

## Requirements

### Requirement: Compare manual and assisted benchmark preparation (R41)

The CLI SHALL measure preparation effort and audit scoped numeric cases against
an independent control without contacting the tested agent or a judge.

#### Scenario: Matched reviewer assignments

- **WHEN** an owner supplies a version 1 pilot plan
- **THEN** require an explicit `sample` of `synthetic` or `observed`, a separate `material` control in the existing R41 format, a nonempty list of matched `pairs` of `a` and `b` request IDs and unique reviewers. Each reviewer supplies one manual and one assisted session on opposite groups. Check each request is assigned exactly once, with distinct business scopes or revisions. Require matching metric, unit, reporting granularity, filter count and revision within each pair.
- **AND** resolve files relative to the plan, accept recorded minutes or a minutes file, validate nonnegative finite numbers and require positive total owner time per session. Reject duplicate submissions, wrong agents, invalid suites, cross-group cases and unknown IDs. Allow a session with no accepted cases by omitting the suite.

#### Scenario: Time active work

- **WHEN** a reviewer runs `benchmark time --out FILE`
- **THEN** use a monotonic timer. Switching activity or pausing closes the previous interval and repeating an activity adds time. Record preparation, drafting, verification and corrections separately from model wait and engineering. Exclude paused time and include time spent on rejected work. Finish by creating a new minutes file the plan can reference. Preserve existing files and leave no partial file on cancellation.

#### Scenario: Independent case audit

- **WHEN** a session submits an offline-valid suite for its assigned requests
- **THEN** use strict type validation for pilot submissions. Reject boolean or string amounts and nonfinite numbers, including tolerances, before scoring.
- **AND** map each ID or its `-alt` to one business question and require distinct wording for a paraphrase. Audit a single fixed scoped numeric target against the matched control scope, revision and exact value without relaxing for tolerance. Count a wrong scope or value as incorrect. Treat missing or conflicting control values as unresolved. Reject unsupported assertions or dynamic references rather than omitting them.
- **AND** report accepted cases, correct, incorrect and unresolved checks, checked accuracy, distinct questions covered, verified coverage, paraphrases and requests without submissions. Count a request once per reviewer, even when both phrasings are accepted.

#### Scenario: Paired effort and quality

- **WHEN** the owner compares both methods
- **THEN** aggregate active owner minutes by phase, model wait and engineering separately, reviewer and request counts, minutes per accepted case and minutes per correct case. Use total minutes divided by total cases and show unavailable rates for zero denominators. Display accuracy and coverage alongside effort.
- **AND** report differences as descriptive observations. Flag unbalanced assignments, unresolved evidence or unequal verified coverage. Withhold a per-correct-case time saving estimate in those cases or with no correct cases. Clearly distinguish synthetic examples from observed work.

#### Scenario: Offline pilot report

- **WHEN** `benchmark pilot PLAN --out DIR` runs
- **THEN** write a deterministic aggregate `pilot.json` and `pilot.md` to a new directory and print a concise summary. Label the sample type and limitations. Keep questions, expected figures, sources, reviewer identities, file references and case IDs out of the reports and terminal summary.
- **AND** validate before writing, return 0 for a valid measurement including bad checks, return 2 for invalid inputs or occupied destinations, and preserve the source material, drafts, suites and baselines. Never call Fabric or a model.
