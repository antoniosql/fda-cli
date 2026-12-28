# Evaluate analytical answers

For a repeatable exercise against a published sandbox agent, follow the
[live validation plan](live-validation.md). It includes a controlled dataset,
SQL checks, identity tests, estimated request counts and recovery steps.

Use a controlled snapshot and a representative identity. The CLI checks the returned
text and measures response time. It cannot infer whether a particular query ran, which
rows the agent read or which security filters the source applied.

## Bind an amount to its context

```yaml
version: 1
agent: sales
cases:
  - id: online-revenue-2025
    question: What was online revenue in 2025 in euros?
    repeat: 3
    policy: majority
    expect:
      - numeric:
          value: 1234567.89
          abs_tol: 0.01
          scope:
            metric: revenue
            period: "2025"
            filters: [online]
            unit: EUR
```

| Answer | Outcome |
| --- | --- |
| Online revenue in 2025 was €1,234,567.89. | Pass |
| Online revenue 2024 was €1,234,567.89. Online revenue 2025 was €900,000.00. | Fail on the 2025 amount |
| Online revenue in Q1 2025 was €1,234,567.89. | Fail on the period |
| Online revenue in 2025 was €1,234,567.89 or €900,000.00. | Unclear |

Supply at least one of `metric`, `period`, `unit` or `filters`. All supplied qualifiers
must appear in one statement, bounded by a line break, a semicolon or sentence-ending
punctuation. Use literal whole words for labels. Case and accents are ignored. The check
does not reconstruct a table header or infer a missing label from the question. Use
`"2025"`, `"Q1 2025"` or `"2025-01"` for a year, quarter or month.

Use `EUR` or `€`, `USD` or `US$`, or a literal unit next to the amount. A bare dollar
symbol is ambiguous for USD. Use value 12 for `12%`. No currency or scale conversion
takes place. With `scope.locale: es-ES`, `1.234` means 1234. With `en-US`, it means
1.234. Without a locale the scoped reading is unclear. Use `abs_tol` or `rel_tol` as
usual. Omit `scope` to keep the original `pick: first` or `pick: any` behaviour.

## Check rankings and table cells

The [fictional sales suite](../examples/analytical/suite.yaml) uses six local checks.
Run `fda-cli validate examples/analytical/suite.yaml` from the source directory to
check the YAML offline. The first question asks for the two leading markets by
2025 revenue, highest first. This answer passes all three assertions.

| Market | 2024 | 2025 |
| --- | ---: | ---: |
| Spain | 600.00 | 720.50 |
| France | 610.00 | 650.00 |

```yaml
expect:
  - ranking: {column: Market, values: [Spain, France]}
  - set: {column: Market, values: [France, Spain]}
  - table_cell: {row_header: Market, row: Spain, column: "2025", value: 720.50, abs_tol: 0.01}
```

| Edit to the answer | Ranking | Set | Cell |
| --- | --- | --- | --- |
| Move France above Spain | Fail | Pass | Pass |
| Swap only the year headers | Pass | Pass | Fail |
| Repeat the Spain row | Fail | Fail | Unclear |

Use `ranking` to check every label in order and `set` when order is immaterial.
Both reject extra, missing or repeated members. Without a table, write
`ranking: [Spain, France]` or `set: [France, Spain]`. Ask for a bulleted list,
consecutive ranks starting at 1, a single comma-separated line or a JSON array
of strings. Only an explicit `[]` satisfies `set: []`. Multiple possible lists
give `unclear`.

Tables need pipe-separated headers and a Markdown separator row. `row_header`
names the column containing the row labels and defaults to the first column.
Quote numeric labels such as `"2025"`. Labels match in full, ignoring case,
accents, surrounding Markdown emphasis and whitespace differences. Duplicate
selected headers, multiple matching rows or tables, inconsistent widths and
multiple amounts in a cell give `unclear`. A missing row or column fails.

For `table_cell`, use `locale: es-ES` or `locale: en-US` to resolve ambiguous
separators. A required `unit` must appear with the amount in the cell. If the
unit appears only in the header, use the whole header as `column`, for example
`"Revenue (EUR)"`. Use `abs_tol` or `rel_tol` as for `numeric`.

## Check ranges, changes and dates

Each remaining question in the example checks a separate answer.

| Check | Passing answer | What it verifies |
| --- | --- | --- |
| `numeric_range` | Revenue in Spain in 2025 was EUR 720.50. | One amount from 720 through 721, including both endpoints |
| `percentage_change` | −25% | A fall from 80 to 60, within 0.1 percentage points |
| `date_interval` | 2024-02-29 to 2024-03-31 | Both exact calendar dates in order |

```yaml
# Each item belongs in the corresponding case's expect list.
- numeric_range:
    min: 720
    max: 721
    scope: {metric: revenue, filters: [Spain], period: "2025", unit: EUR}
- percentage_change: {from_value: 80, to_value: 60, abs_tol: 0.1}
- date_interval: {start: "2024-02-29", end: "2024-03-31"}
```

Ranges and percentage changes accept the same optional `scope` as a scoped number.
Conflicting amounts or unresolved separators give `unclear`. For a percentage,
supply either `value: -25` or a positive `from_value` and a `to_value`. The CLI
calculates `100 * (to_value - from_value) / from_value`. Use `abs_tol` in
percentage points or `rel_tol` as a ratio. The answer must include `%`.
Prefer explicit signs. Common phrases such as “fell by 25%” and “bajó un 25 %”
also count as decreases. Negated or conflicting directions give `unclear`.

Ask for one date interval on one line. Use `YYYY-MM-DD` dates joined by a dash
or a connector such as `to`, `through` or `al`. The forms `between … and …` and
`entre … y …` also work. Two unrelated dates fail. Multiple intervals give `unclear`.

Inspect reason codes and extracted evidence in the private JSON or JSONL results.
When a check changes, the CLI warns and skips relative thresholds and metric
deltas for the affected comparison. Absolute rules still apply.

## Score an explanation

```yaml
version: 1
agent: sales
cases:
  - id: online-growth
    question: How did online revenue change from 2024 to 2025, and why?
    expected_answer: >
      Revenue rose because the number of orders increased.
      Average order value was stable.
    expect:
      - geval: {rubric: correctness, threshold: 0.90}
      - geval: {rubric: completeness, threshold: 0.80}
      - factual_correctness: {mode: f1, threshold: 0.85}
```

The example thresholds are illustrative. A score equal to the threshold passes.
The CLI compares the unrounded score, so 2/3 fails a threshold of 0.67. Each assertion
has its own verdict. A failed numeric check still fails the attempt. Blank answers
fail the scored checks. An uninterpretable score is `unclear` and excluded from means.

The standard installation includes both scorers. They use your configured model to
judge the evidence and compute the final scores locally. The `geval` check sends the
question, answer, reference and one versioned rubric. The model returns a numeric
score from 0 to 10 and a reason. The CLI divides by ten, so 8.5 becomes 0.85.

| Check | What the score measures |
| --- | --- |
| `geval.correctness` | Agreement of stated facts, figures and causes with the reference |
| `geval.completeness` | Coverage of requested parts of the question, including an explanation |
| `factual_correctness.precision` | Fraction of answer claims supported by the reference |
| `factual_correctness.recall` | Fraction of reference claims covered by the answer |
| `factual_correctness.f1` (default mode) | Harmonic mean of precision and recall, zero when both are zero |

For example, if the reference contains two facts and the answer states just one
of them accurately, precision is 1, recall is 1/2 and F1 is 2/3. An incomplete
reference can also make a correct addition appear unsupported. Review disagreements
before concluding that an answer is wrong.

For each direction the judge extracts distinct claims, then verifies each claim by
ID against the other text. Missing or repeated IDs, duplicate claims, an empty claim
set or an ambiguous decision leave that direction and its dependent scores unclear. The binary
`llm_judge` retains its nested `expected_answer`. The two scored checks use the
shared case-level reference.

### Configure the optional evaluators

Use the [shared judge configuration](local-evaluation.md#use-a-judge). Choose a model
that follows JSON schemas. The default uses prompt instructions alone. Enable
`judge.json_mode` if the server supports an explicit JSON option. Set
`judge.temperature: null` to omit the sampling parameter.

Save a suite in the configured suites directory. Run these commands from the directory
containing `fda-cli.yaml`. Omit `--env-file .env` when using shell variables alone.
Shell values take precedence. The CLI reads a file only when explicitly selected.

```sh
fda-cli validate
fda-cli run --env-file .env --agent sales --env local --out out/review
fda-cli report out/review/results.json
```

Validation and reporting work offline. Missing judge settings for selected scored
checks cause exit 2 before Fabric is queried. An unavailable judge causes exit 3.

### Estimate judge requests

For valid, nonempty answers before retries, allow one request per binary check or
rubric. Precision or recall alone takes two requests. F1 uses both directions and
takes four. Selecting all three factual modes together also takes four requests.
The [live pilot](../tests/live/judged/answers.yaml) therefore needs seven judge
requests for its six checks. The Fabric question budget does not limit model calls.

The first metric that needs a direction records its calls and tokens. For example,
when precision and recall run first, F1 reuses both results and records zero new
calls. Each repeat, concurrent attempt and calibration record gets separate evidence.

### Migrate earlier scores

Existing suites and thresholds remain valid. The built-in evaluators use their own
prompts and scoring rules, so earlier numerical scores can differ. Historical reports
remain readable. [Recalibrate on reviewed answers](#calibrate-against-reviewed-answers)
and save a new reviewed baseline before using relative thresholds for these checks.

## Interpret repeated answers

For `pass, fail, pass` under majority, the case passes and is unstable. The attempt pass
rate is 2/3. Only the first and third verdicts match, so verdict consistency is 1/3.
Three failures give perfect agreement and zero passes.

- The attempt rate pools passes, failures and errors. It excludes skipped, unclear and
  unstarted attempts. A transport retry adds no attempt.
- Verdict consistency compares all pairs of passes and failures within a case. Each
  eligible case has equal weight in the run summary.
- Value consistency compares normalised figures per scoped assertion. Two figures can
  both fall inside tolerance and still differ. Fewer than two observations yield `n/a`.
- Version 2 saves counts, scores and fingerprints in JSON. Reports read older files
  offline, showing unknown planned counts as `?`. Mean scores with one observation
  stay private. Changing the evaluator or a shared scoped or scored expectation
  disables relative thresholds with a warning. Absolute rules remain active.

## Calibrate against reviewed answers

The [draft set](../examples/quickstart/calibration.yaml) contains 20 synthetic English
and Spanish records with proposed labels. Have a reviewer assign each label against
a common criterion using a [blind copy](live-validation.md#human-review-and-calibration)
before using it as evidence. Keep this file outside agent
suite directories. The [calibration schema](../schema/calibration.v1.json) describes it.

From the repository root, configure the [judge](local-evaluation.md#use-a-judge)
in `.env`. Save an independently reviewed copy of the draft as `reviewed.yaml` in
a private directory such as `out/`. The draft compares the binary judge, correctness
rubric and factual F1. Budget six judge requests per complete record, about 120 for
all 20 records before retries.

```sh
fda-cli calibrate out/reviewed.yaml --env-file .env --config examples/quickstart/fda-cli.yaml --out out/calibration
```

Calibration contacts the judge without asking Fabric. It needs no workspace or agent IDs.
A dedicated configuration needs only `version: 1`, `agents: {}` and the `judge` block.
Fabric authentication is independent of the optional judge key.
Labels and the human criterion stay local. Keep `calibration.json` private. It contains
record IDs, labels, judge explanations, usage and the dataset fingerprint.
`calibration.md` shows aggregate results. Neither file replaces a run baseline.

Agreement and coverage use human passes and failures as the denominator. A judge
abstention reduces both. False acceptance measures human failures the judge passed.
False rejection measures human passes it failed. Human abstentions remain visible
in the matrix. Missing classes yield unavailable rates. A completed comparison exits
0 regardless of agreement. A service failure exits 3 and marks partial evidence
incomplete. Usage includes requests and retries for the interrupted check. A failed
request adds no verdict to the matrix. Missing token counts appear as `n/a`.
Compare costs and disagreements before selecting a judge. Test any
threshold tuned here on fresh reviewed records.
