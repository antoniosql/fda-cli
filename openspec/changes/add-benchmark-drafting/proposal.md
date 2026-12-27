# Change: Assist data owners with benchmark preparation

## Why

Teams often have KPI definitions, recurring questions and trusted reports before
they have a test suite. Writing variations and translating each business rule into
a check takes time. We want to measure how much work drafting assistance saves
once verification and corrections are included.

## What Changes

For [v0.2](../../../docs/roadmap.md#v02--advanced-evaluation), propose
[assisted benchmark drafting (R41)](specs/benchmark-drafting/spec.md). Generate
candidate questions and checks from material the team selects. Keep drafts
separate from runnable tests until the data owner verifies the expected answers
and approves the cases.

## Impact

- Preserve the existing CSV import for teams with prepared question and answer pairs (R3).
- Export regular suites for offline validation (R1) and scoped numeric checks (R24).
  Fixed references work independently of versioned references (R40).
- Keep post-failure recommendations for agent configuration in v0.3 (R18, R19).
  Drafting a benchmark never edits the agent or changes its baseline.

See the [review workflow and pilot](design.md) and [implementation tasks](tasks.md).
