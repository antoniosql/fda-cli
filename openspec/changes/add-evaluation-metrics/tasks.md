# Tasks for analytical evaluation

Implement in order. Cover every named scenario in the [deltas](specs/) with a pytest
case that includes the requirement ID and scenario name, e.g.
`# R24 scenario: Only the requested year supplies the value`. Use fictitious evidence.
Keep live provider checks separate from the offline suite.

### Verification notes

- R30 makes both rubric checks and all three factual modes available in the base
  installation. Run the offline suite with `python -m pytest` in the development
  environment. Use a mock HTTP judge to check structured replies, scoring, evidence
  reuse, request counts, token accounting and failure isolation across attempts.
- Earlier scores can differ from the built-in versions. Recalibrate with reviewed
  labels and save a fresh reviewed reference for relative comparisons.
- The [sample records](../../../examples/quickstart/calibration.yaml) retain provisional
  labels. The [reviewed v1 set](../../../docs/live-validation.md#human-reviewed-calibration-v1)
  is versioned separately with a private copy and a documented fingerprint. Measured
  usage covers requests and tokens. Archive after the core evaluation change as
  specified in the [proposal](proposal.md).

## 1. Scoped numeric checks (R24)

- [x] 1.1 Extend the version 1 suite model and loader with `numeric.scope`. Detect explicit `pick` conflicts and report file, line and field. Regenerate the JSON Schema.
- [x] 1.2 Implement statement boundaries, literal label matching, period exclusion, unit handling, locale resolution and ambiguity detection before tolerance checks.
- [x] 1.3 Record unambiguous amounts and reason codes privately. Test swapped years, filters, unit mismatches, missing values, multiple claims, formats, rounding and unchanged unscoped behaviour.

## 2. Scored assertions and G-Eval (R25)

- [x] 2.1 Add the shared case reference, `geval` model, score contract and preflight checks after selection. Regenerate the schema and test existing CSV and binary judge cases.
- [x] 2.2 Verify both built-in rubrics against a live judge endpoint on Python 3.11–3.13. Check the destination and document [compatible settings](../../../docs/live-validation.md#exploratory-calibration-on-2026-12-26).
- [x] 2.3 Implement both versioned rubrics with explicit steps. Capture per-metric requests, usage and elapsed time. Bound judge concurrency and keep Fabric question counts intact.
- [x] 2.4 Test scoring boundaries, blank answers, invalid output, provider failures and independent failures with a fake scorer. Check deterministic selection without a configured judge.

## 3. Factual correctness (R26)

- [x] 3.1 Add the `factual_correctness` model and mode validation. Regenerate the schema and verify that factual and rubric checks can coexist.
- [x] 3.2 Implement factual scoring and record evaluator settings. Verify dedicated judge authentication, usage accounting and data isolation for every model call.
- [x] 3.3 Test precision, recall and F1 independently using controlled responses with omitted and unsupported claims. Reuse the R25 preflight, boundary and failure tests.

## 4. Consistency and reporting (R27)

- [x] 4.1 Persist planned repeats and compute per-case and run metrics. Test unequal repeat counts, partial budgets, retry accounting, errors, abstentions, all-fail cases and changing figures within tolerance.
- [x] 4.2 Write schema version 2 JSON and incremental case records. Read existing version 1 files. Test round trips and incomplete evidence.
- [x] 4.3 Implement comparison fingerprints, percentage-point differences and warnings. Verify existing absolute rules, case aggregation and saved threshold decisions.
- [x] 4.4 Update terminal and Markdown summaries. Test offline reproduction, denominators, missing scores and privacy of Markdown, JUnit and command output.

## 5. Calibration (R28, shared with core task 3.6)

- [x] 5.1 Define the calibration file schema and CLI. Replay frozen responses with the R10, R25 and R26 evaluators. Verify no Fabric calls, label leakage or baseline writes.
- [x] 5.2 Verify the 20 human-labelled English and Spanish examples against the original inputs and common criterion. Record the version and fingerprint of the blind review.
- [x] 5.3 Write JSON and Markdown results. Verify the confusion matrix, rates, small sets, missing classes, incomplete evaluations, cost evidence and exit codes.
- [x] 5.4 Compare all three evaluators on the same human labels. Document [errors, abstentions, usage and the F1 comparison](../../../docs/live-validation.md#human-reviewed-calibration-v1) for core task 3.6.

## 6. Acceptance

- [x] 6.1 Reproduce the scoped wrong-year failure, a missing explanation, an unsupported fact and the three-attempt majority example in an offline workflow with fake scorers.
- [x] 6.2 Verify the built-in evaluators on the configured service with synthetic data. Record [versions, usage and limitations](../../../docs/live-validation.md#exploratory-calibration-on-2026-12-26). Verify deterministic checks without judge credentials.
- [x] 6.3 Update the user guide, command help, quickstart and changelog only for shipped behaviour. Validate schemas, run pytest, Ruff, mypy and strict OpenSpec validation.
