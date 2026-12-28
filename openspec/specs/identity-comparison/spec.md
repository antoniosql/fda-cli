# Identity and row-level security comparisons

## Purpose

Check the source visibility and agent answers of distinct identities on a
controlled dataset. Detect unexpected agreement, differences and forbidden
content while isolating each profile's evidence and baseline. See the
[usage guide](../../../docs/identity-comparison.md).

## Requirements

### Requirement: Compare identical questions under distinct identities (R45)

The CLI SHALL automate comparisons of declared visibility profiles against
one published target and a controlled snapshot. Require independent source
and answer evidence. Keep identity data and results private.

#### Scenario: Offline identity plan

- **WHEN** `identities validate PLAN --config FILE` or `identities run` loads a version 1 YAML plan
- **THEN** require an environment, snapshot, ordered unique case IDs, one reviewed unfiltered source count and at least two named profiles. Each profile selects a configured suite agent, explicit authentication, a visibility label and a nonnegative expected row count. Reject unknown keys, duplicate inputs, mismatched visibility counts, malformed credentials and inline secrets without echoing private data.
- **AND** resolve the suites across files. Require identical selected questions and the same configured workspace, item and endpoint. Allow different local expectations and repetitions. Require deterministic checks on answer content. Reject missing cases, prior turns, judge checks, query-step checks and external numeric references. Validate offline without credentials, network or output writes.

#### Scenario: Independent credentials and renewal

- **WHEN** running the plan
- **THEN** select each signed-in Azure CLI user through an explicitly named configuration directory variable, or a service principal via a distinct prefix for its Azure environment variables. Support secret and certificate credentials. Never fall back to ambient credentials, change the parent environment or sign in.
- **AND** detect duplicate or unresolved principals before source or target calls. Bind CLI tokens to the selected account during acquisition and renewal. Keep tokens opaque. Expose only a stable nonsecret fingerprint to baseline matching. Sanitise credential errors.

#### Scenario: Unfiltered source controls

- **WHEN** the operator runs a plan with a reviewed SQL, DAX or KQL count
- **THEN** validate a single count of all rows over one named source through the R43 grammar. Reject filters, constants, credentials and unsupported destinations. Read it once per identity with that profile's own credential before opening any MCP session. Never execute suite `reference_query` metadata.
- **AND** require the exact declared row count for each profile. A successful zero count is distinct from an access denial. A mismatch fails the decision with exit 1 and prevents questions. Invalid or unavailable reads and authentication failures return exit 3 and cannot verify visibility.

#### Scenario: Equivalent questions and strict evidence

- **WHEN** all controls match
- **THEN** use separate target sessions and evaluation contexts per profile. Execute the selected questions in plan order with their existing repetitions and the configured concurrency. Apply `run.max_questions` to the entire comparison. Reject a short budget with exit 1 before making calls.
- **AND** require all planned attempts to pass the profile's checks. Surface failures of forbidden-content checks even when the majority passes. Check forbidden text in the original response as well as the evaluated answer when a verified export notice was separated. Treat refusal, zero, unclear, missing answers and target errors separately. Never let a skipped check, an error or missing coverage count as verified access. No judge calls.

#### Scenario: Expected and unexpected differences

- **WHEN** two or more profiles finish
- **THEN** compare every selected case once per unordered pair of profiles. For comparable numeric checks with stable readings, distinguish expected equality or differences from unexpected agreement or differences even inside tolerance. Require matching scopes and units. Treat other content checks as profile-specific verdicts and distinguish unavailable evidence. Report affected case IDs, profile positions and totals. A demonstrated mismatch, missing required evidence or failed profile decision exits 1. Infrastructure failure exits 3.

#### Scenario: Isolated identity baselines

- **WHEN** comparing a profile to a previous run or explicitly updating its baseline
- **THEN** record the profile, visibility, snapshot, principal fingerprint, target, control and source counts in private run metadata. Keep baselines separate per identity context. Reject cross-profile, cross-target and unlabelled baseline reuse in either direction, including for non-reference cases. Never classify such pairs as regressions or emit deltas. Only accept successful control evidence for baseline updates. Preserve ordinary runs and old files.

#### Scenario: Safe comparison and replay

- **WHEN** a comparison is saved
- **THEN** isolate per-profile results and incremental attempts in separate directories. Preserve the decision in private `comparison.json`. Render the same Markdown and JUnit offline via `identities report` without credentials, original suites or new reads. Prevent overwriting previous runs or inputs.
- **AND** keep account names, labels, credential settings, source statements, counts read from the source, answers, extracted figures and provider errors out of shared summaries. Use stable positions and case IDs. Never log tokens. Leave existing `run` and `report` commands compatible.
