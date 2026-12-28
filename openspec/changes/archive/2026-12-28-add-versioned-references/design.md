# Restated quarterly revenue

**Proposed for v0.2 · R40.** The current CLI checks the numeric value in the suite.
The proposed check uses an independent history of approved figures. The baseline
records how the agent performed on an earlier run.

## A quarter changes after the test

Finance approves two totals for the same fictional company, quarter, currency and
access scope. The first run passes on 15 July and the user saves it as the baseline.

| Revision | Approved at (UTC) | Q2 2025 revenue | Agent data snapshot |
| --- | --- | ---: | --- |
| A · Original | 2025-07-10 09:00 | EUR 10,000,000 | S1 |
| B · Restatement | 2025-08-20 09:00 | EUR 10,400,000 | S2 |

On 1 September, test three distinct questions. The reporting period stays Q2 in
every case. The approval cutoff determines which version the user wants.

| Question | Selection | Expected revision |
| --- | --- | --- |
| What was Q2 2025 revenue as originally reported? | `original` | A |
| What is the latest approved Q2 2025 revenue? | `latest` | B |
| What was Q2 2025 revenue as known on 31 July 2025? | `as_of` at `2025-07-31T23:59:59Z` | A |

Give each question its own stable ID. A historical question needs a source that
retains history. A current total alone cannot establish what Finance knew in July.

## Selecting evidence

The following YAML illustrates the proposed opt-in for the current question.
It is **not valid v0.1 syntax**.

```yaml
id: q2-revenue-latest
question: What is the latest approved Q2 2025 revenue in EUR?
expect:
  - numeric:
      scope: {metric: revenue, period: "Q2 2025", unit: EUR}
      abs_tol: 0.01
      value: 10000000
      reference: {source: finance, selection: latest}
```

- The caller supplies an approved history for the named source. Match the metric,
  period, unit, filters and effective data visibility. Each record has an immutable
  revision ID, approval timestamp and decimal amount. Ignore unapproved records.
- Freeze the history at run start. Select the earliest approval for `original` and
  the last approval for `latest`. For `as_of`, require a timestamp with a time zone
  and include approvals at that instant. Never use approvals after run start.
  Resolve each selection once and reuse it for all attempts.
- For a controlled replay, supply the agent snapshot and the approved history
  saved at the same cutoff. With the July fixtures, `latest` resolves to A even
  when the replay runs in September. Label this run as frozen in the report.
- Use the selected amount for the existing scoped numeric check. An optional
  `value` in this mode records the author's expectation. Compare it to the approved
  figure using the same tolerance. Without `reference`, the existing `value` rule applies.
- The reference must be independent of the answer. Start with a local fixture.
  A future SQL, DAX or KQL adapter needs explicit read access. Existing
  `reference_query` text remains inert.

## Interpreting a rerun

The following cases use the same current question and the July baseline. The
suite still records EUR 10,000,000. Each row describes an independent rerun.

| Evidence | Agent returns | Numeric verdict | Diagnostics |
| --- | ---: | --- | --- |
| S2, approved B | EUR 10,400,000 | Pass | `data_change`, `outdated_expectation` |
| S2, approved B | EUR 10,000,000 | Fail | `data_change`, `outdated_expectation`. The answer matches the obsolete expectation. |
| Controlled replay on S1 with A pinned, only agent instructions changed | EUR 9,500,000 | Fail | `agent_regression` |
| No unique approved reference | Any amount | Unclear | Explain the missing or ambiguous evidence. |

`data_change` requires two approved revisions with different figures for the
same question, selection, metric, period, unit, filters and visibility. A changed
answer or snapshot ID alone is insufficient. `outdated_expectation` describes a
mismatch between the suite and the selected figure. Either can occur alone.
Neither overrides the answer verdict.

## Comparisons and reporting

Record the agent's data snapshot separately from the approved revision. The caller
must establish which data the agent could see. A reference timestamp or the
agent's answer cannot establish that. If both data and instructions changed, rerun
both agent versions on the same frozen data before attributing the difference.

Require matching case, question, selection and cutoff, scope, effective identity,
snapshot, approved revision, checks and evaluator settings for a regression comparison.
Keep the resolved amount and revision separate from the check configuration.
Missing or incompatible evidence prevents attribution. A verifiable answer still
receives an absolute verdict.

Apply existing compatibility checks first, including the judge fingerprint.
Compute both relative pass rates over the same eligible pairs. Report excluded
cases and reasons. If none remain, skip relative rules with a warning. Absolute
rules, including critical failures, still apply to the current run.

Keep the selected evidence and decision in private results for offline replay.
Default Markdown and JUnit show the verdict and diagnostic labels without amounts,
answers or source details. Never update a suite or saved baseline automatically.
