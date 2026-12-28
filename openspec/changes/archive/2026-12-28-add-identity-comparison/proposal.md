# Compare identities and row-level visibility (R45)

## Why

The lab uses two suites with identical questions and different expected answers.
Selecting another suite does not switch the signed-in user. A denied request,
an empty result and a successful restricted read have different meanings.

## What Changes

Add a reviewed local plan for `identities validate` and `identities run`.
Bind each suite to an isolated credential, run a common unfiltered row count
at the source under each identity and check the same questions on one published
target. Compare outcomes with each profile's expectations and keep individual
baselines separate. Replay a private comparison offline.

## Impact

Reuse version 1 suites, R38 credentials, the R43 read-only adapters and the
existing runner. A source count and answer checks cover the tested examples
only. Operators supply their own signed-in profiles, permissions, policies
and snapshot. The CLI never changes them. See the [tasks](tasks.md) and
[scenarios](specs/identity-comparison/spec.md).
