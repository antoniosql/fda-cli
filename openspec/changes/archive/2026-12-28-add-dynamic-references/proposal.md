# Dynamic references for v0.2 (R43)

## Why

When a warehouse refreshes, yesterday's expected value can be stale. Let a team
use a reviewed read against a Fabric SQL endpoint, a Power BI semantic model or
an Eventhouse as independent evidence for a scoped numeric check.

## What Changes

Introduce `selection: query` and an explicitly supplied local query catalog.
Check the source, scope, environment and read-only form offline. Resolve each
selected query once before asking the agent. Preserve the observed value and
comparison context privately. See the [scenarios](specs/dynamic-references/spec.md)
and [tasks](tasks.md).

## Impact

Reuse R24 and R40 for checks, repetitions, stale expectations and comparisons.
The operator reviews the catalog and grants only read access. Existing free-text
`reference_query` remains metadata. No automatic execution of suite text, no
agent-generated queries, no changes to agent publishing or source permissions.
