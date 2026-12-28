# Check a restated figure

For a current value read directly from a source, see [dynamic SQL, DAX and KQL
references](dynamic-references.md). The workflow below uses historical approvals.

Finance originally approved Q2 revenue of EUR 10,000,000 on 10 July. On 20 August
it approved EUR 10,400,000 for the same quarter. To test the agent in September,
choose which figure each question asks for. Keep a separate case ID for each
question so that reruns compare the same business request.

| Selection | Question | September expectation |
| --- | --- | --- |
| `original` | What did Finance first report for Q2? | EUR 10,000,000 |
| `latest` | What is the current approved total for Q2? | EUR 10,400,000 |
| `as_of` | What did Finance know at the end of July? | EUR 10,000,000 |

## Validate the fictional example offline

From a source checkout, validate the [three cases](../examples/revisions/suite.yaml)
and [September history](../examples/revisions/september.yaml) together.

```sh
fda-cli validate --config examples/revisions/fda-cli.yaml --references examples/revisions/september.yaml
```

```yaml
- id: q2-revenue-latest
  question: What is the latest approved Q2 2025 revenue in EUR?
  severity: critical
  expect:
    - numeric:
        scope: {metric: revenue, period: Q2 2025, unit: EUR}
        reference: {source: finance, selection: latest}
        value: 10000000
        abs_tol: 0.01
```

With `numeric.reference`, the approved amount supplies the expected result for
the [scoped numeric check](analytical-evaluation.md). The optional `value`
captures what the author expected when writing the suite. If it differs from
the approved amount beyond the check's tolerance, the report shows
`outdated_expectation`. A response of “Revenue Q2 2025 was EUR 10,400,000”
passes here. An answer of EUR 10,000,000 fails despite matching `value`.
For a fixed check omit `reference` and provide `value` as usual.

For a historical question, use a timestamp with an explicit time zone.
The cutoff includes approvals at that instant.

```yaml
reference: {source: finance, selection: as_of, as_of: "2025-08-20T09:00:00Z"}
```

## Supply independent evidence

Keep the history outside the suite directory. Use a reviewed report or another
independent record of approvals. The CLI reads local YAML and leaves any
`reference_query` text in the suite untouched.

```yaml
version: 1
identity: finance-reader
visibility: all-markets
snapshot: S1
frozen_at: "2025-07-15T12:00:00Z"
records:
  - source: finance
    scope: {metric: revenue, period: Q2 2025, unit: EUR}
    visibility: all-markets
    revision: A
    approved: true
    approved_at: "2025-07-10T09:00:00Z"
    amount: "10000000.00"
```

- Set `visibility` to the effective access scope of the caller. Match the source,
  metric, period, unit, set of filter labels and visibility exactly. Missing
  labels never act as wildcards. `locale` only affects parsing the answer.
- Give each revision an immutable ID, an approval flag, a decimal amount and,
  for approved records, a zoned approval timestamp. Quote amounts to preserve
  decimal precision in the history. Unapproved rows cannot supply an answer.
- Use a stable, nonsecret label for `identity` and identify the data visible
  to the agent separately in `snapshot`. Omitting either prevents regression
  attribution. For controlled replay set `frozen_at` and supply the matching
  snapshot. Omit `frozen_at` for a current run. These are declarations by the
  caller. The CLI cannot change the data behind the published agent or verify
  its permissions.
- The CLI resolves each selection once at run start. Only approvals at or
  before run start, the historical cutoff and the frozen cutoff, where present,
  are eligible. `original` takes the earliest and `latest` or `as_of` the last.
  Use a source that retains history for historical questions.

An invalid history file returns exit code 2 before authentication. An omitted
history, absent approval, conflict at the selected revision or incompatible
visibility yields `unclear` with a diagnostic. Check these counts even on a
passing run. The critical failure rule applies to failures and target errors.

## Compare two runs

For a live test, adapt the example to your own data, set the workspace and
agent IDs and [sign in](local-evaluation.md). Run each command against the
corresponding agent snapshot. The [July history](../examples/revisions/july.yaml)
and September history illustrate the same approval process at different times.

```sh
fda-cli run --config examples/revisions/fda-cli.yaml --agent sales --env local --references examples/revisions/july.yaml --out out/july
fda-cli run --config examples/revisions/fda-cli.yaml --agent sales --env local --references examples/revisions/september.yaml --baseline out/july/results.json --out out/september
fda-cli report out/september/results.json
```

`data_change` requires two different approved revisions with different amounts
for the same question and selection under the same scope and visibility.
A changed snapshot alone cannot establish this. In the example the current
case receives both `data_change` and `outdated_expectation` regardless of
whether the answer passes. A stale answer still trips the critical rule.

For an attribution test, rerun against the same frozen July snapshot and
history with only the agent instructions changed. If the stable case now fails
the numeric check, the report shows `agent_regression`. Keep the question,
identity, snapshot, approval, selection, checks and evaluator settings fixed.

The overall pass rate covers the current run. For comparisons involving
versioned checks, both relative rates use the same eligible pairs. The report
lists exclusions and explains when no pairs remain. A changed judge fingerprint
or incompatible evaluator settings still suppress relative thresholds.
Keep `results.json`, `results.jsonl`, histories and baselines private. JSONL
captures the evidence as each case finishes. JSON also records the comparison
and final decision. Offline reports reuse that decision without reading the
source. Default Markdown and JUnit show diagnostic labels without source details,
answers or amounts.
