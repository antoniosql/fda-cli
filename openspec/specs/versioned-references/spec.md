# Versioned numeric references

## Purpose

Check scoped figures against a trusted history at an explicit approval cutoff.
Separate data revisions and stale suite expectations from regressions on
comparable snapshots. See the [local workflow](../../../docs/versioned-references.md).

## Requirements

### Requirement: Evaluate a figure against an approved revision (R40)

For an explicitly versioned numeric check, the CLI SHALL select independent
evidence for the requested period, scope and approval cutoff. It SHALL distinguish
the answer verdict from a changed figure, a stale expectation and a regression.

#### Scenario: Correct answer after a restatement

- **GIVEN** a passing July baseline and a suite expectation of EUR 10,000,000 for the latest Q2 2025 revenue
- **WHEN** Finance approves EUR 10,400,000 in August and the agent returns that amount in September
- **THEN** pass the numeric check and record both `data_change` and `outdated_expectation`
- **AND** exclude the changed pair from regressions, fixes and relative pass rates

#### Scenario: Stale answer matches the old expectation

- **WHEN** the current question still receives EUR 10,000,000 after the approved amount becomes EUR 10,400,000
- **THEN** fail the check against the approved figure and retain both diagnostics
- **AND** apply the configured critical failure rule even when the changed pair is excluded

#### Scenario: Original and historical questions

- **WHEN** the same quarter is requested as originally reported or as known before the second approval
- **THEN** use the first approved figure and accept the original amount
- **AND** an `as_of` cutoff exactly at the second approval selects the revised amount

#### Scenario: Approval during repeated attempts

- **WHEN** Finance approves a revision after the first attempt of a repeated case
- **THEN** use the same reference for every attempt and consider the revision only on a subsequent run

#### Scenario: Regression on frozen data

- **GIVEN** a passing stable case with the same frozen snapshot, approved revision, question, identity, scope, checks and evaluator
- **WHEN** only the agent instructions change and the stable case now fails the numeric check
- **THEN** record `agent_regression` and count one regression under the existing relative rules

#### Scenario: Insufficient evidence

- **WHEN** the requested history has no matching approval, conflicting approvals or incompatible visibility
- **THEN** return `unclear` for the check and explain the gap without falling back to the static value or a later figure
- **AND** do not infer an agent regression

#### Scenario: Partially comparable suite

- **WHEN** some cases change snapshot or lack comparable baseline evidence while other cases remain comparable
- **THEN** retain absolute verdicts where the current reference is known and identify excluded pairs
- **AND** use only the same eligible pairs on both sides of relative thresholds, skipping relative rules with a warning if none remain

#### Scenario: Offline replay and legacy suites

- **WHEN** a result is rendered after another revision is approved
- **THEN** reproduce the recorded verdict and diagnostics without querying the source, rewriting the suite or replacing the baseline
- **AND** keep amounts and answers out of default Markdown and JUnit
- **AND** suites without a versioned reference retain their existing behaviour
