## ADDED Requirements

### Requirement: Attempt pass rate and consistency (R27)

The CLI SHALL report attempt pass rate separately from the case pass rate. It SHALL
compute [verdict and value consistency](../../design.md#attempt-metrics) for repeated
attempts. These descriptive metrics preserve the case policies, `unstable` flag,
R13 thresholds and exit codes.

#### Scenario: Majority can hide a failure

- **GIVEN** one case with `repeat: 3` and `policy: majority`
- **WHEN** the attempts are `pass`, `fail`, `pass`
- **THEN** the case passes, is unstable and the case pass rate is 1/1
- **AND** `attempt_pass_rate` is 2/3 and `verdict_consistency` is 1/3 because only one of the three pairs agrees

#### Scenario: Stable failures

- **WHEN** a case fails three times
- **THEN** its attempt pass rate is 0/3 and verdict consistency is 3/3
- **AND** the case fails without being flagged as unstable

#### Scenario: Different amounts can pass

- **GIVEN** expected 100 EUR with absolute tolerance 1 for the same scope
- **WHEN** three attempts return “100.00 EUR”, “100,00 €” and “101 EUR”
- **THEN** all three pass and verdict consistency is 3/3
- **AND** `value_consistency` is 1/3 because only two normalised amounts are identical

#### Scenario: Partial evidence

- **GIVEN** six planned attempts and one unstarted repetition
- **WHEN** observed statuses are `pass`, `error`, `unclear`, `skipped`, `fail`
- **THEN** show 5/6 attempted, count each status separately and report attempt pass rate 1/3
- **AND** only the pass and fail form a verdict pair, so verdict consistency is 0/1
- **AND** retries within a single question add no attempts

#### Scenario: No denominator

- **WHEN** there are no passing, failing or errored attempts
- **THEN** the attempt pass rate is null and displayed as unavailable
- **AND** each consistency measure with fewer than two comparable observations is also unavailable

#### Scenario: Different repeat counts

- **WHEN** one case passes once and another passes twice and fails once
- **THEN** the run attempt pass rate is 3/4 and the case pass rate under majority is 2/2
- **AND** the run verdict consistency is 1/3 from one eligible case out of two

### Requirement: Reproducible metric reports (R27)

The CLI SHALL persist the counts, rates and evidence defined by the
[result contract](../../design.md#result-contract) and apply the
[comparison rules](../../design.md#comparing-runs). Terminal and Markdown summaries
SHALL identify the denominator of each displayed rate. Preserve default report privacy
and support rendering original results offline.

#### Scenario: Offline rendering and privacy

- **GIVEN** two scores of 0.6 and 1 and one unusable result for the same configured metric
- **WHEN** a saved run is rendered without the suite, baseline or credentials
- **THEN** Markdown reports a mean of 0.8 from two scores and one unavailable result
- **AND** shared outputs omit answers, extracted amounts, references, individual scores and judge explanations
- **AND** JSON and JSONL retain per-attempt evidence and JUnit retains one test per case

#### Scenario: Compatible and incompatible comparisons

- **GIVEN** two runs of a case with matching evaluation settings
- **WHEN** the attempt pass rate moves from 1/2 to 2/2
- **THEN** the case shows a change of +50 percentage points without a new threshold
- **AND** changing a scope, reference, rubric, mode, threshold, evaluator version, prompt or judge connection suppresses relative rules and deltas with a warning
- **AND** a failing critical case still triggers the absolute rule

#### Scenario: Historical results

- **WHEN** a schema version 1 file lacks planned repeats and new metrics
- **THEN** preserve the recorded decision, derive only rates supported by stored attempts and mark missing information unavailable
- **AND** a comparison requiring a missing or different evaluator fingerprint warns and applies only absolute rules
