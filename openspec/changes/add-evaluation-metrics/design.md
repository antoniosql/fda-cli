# Design for evaluating analytical answers

**v0.1.** The [usage guide](../../../docs/analytical-evaluation.md) demonstrates the
suite syntax and calibration workflow.

## Suite authoring

Start with the smallest check that can establish the answer. Use a scoped number for a
specific figure. Add a judge only when the meaning of the explanation matters. The following
fictional suite demonstrates all three checks together. Thresholds illustrate configuration
and have no default or claim of empirical validity.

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
            unit: EUR
            filters: [online]
      - max_latency_s: 60

  - id: online-revenue-change
    question: How did online revenue change from 2024 to 2025, and why?
    expected_answer: >
      Online revenue rose because order volume increased.
      Average order value was stable.
    expect:
      - geval: {rubric: correctness, threshold: 0.90}
      - geval: {rubric: completeness, threshold: 0.80}
      - factual_correctness: {mode: f1, threshold: 0.85}
```

In the first case, a line such as `Online revenue 2025 was €1,234,567.89.` supplies all
the evidence. A line about 2024 cannot supply the amount for a separate line about 2025.
For the second case, “Online revenue rose” agrees on direction and omits the explanation.
“Revenue rose because prices increased” introduces a cause the reference does not support.
The [evaluation scenarios](specs/evaluation/spec.md) specify these distinctions.

### Input rules

| Field | Contract |
| --- | --- |
| `numeric.scope` | Optional nonempty map of literal qualifiers. At least one of `metric`, `period`, `unit` or `filters` is required. `pick` is incompatible with a scope. |
| `scope.metric`, `scope.filters` | A nonblank metric label and a nonempty list of distinct nonblank filter labels, respectively. All supplied labels must match. |
| `scope.period` | A quoted year, quarter or month in `YYYY`, `Qn YYYY` or `YYYY-MM` form, with quarters 1–4 and months 01–12. Match the entire period at the declared granularity. |
| `scope.unit` | One literal unit token. Recognise `EUR` and `€` as equivalent, and `USD` and `US$` as equivalent. A bare `$` is ambiguous for USD. Use the displayed percentage scale, so `12%` has value 12. |
| `scope.locale` | Optional `es-ES` or `en-US` to resolve ambiguous separators. Without it, a scoped token with multiple readings is `unclear`. |
| `case.expected_answer` | A shared nonblank text reference required by either new judge assertion. Existing `llm_judge.expected_answer` remains valid and local to that assertion. CSV import stays unchanged. |
| `geval.rubric` | Required `correctness` or `completeness`. Selects versioned steps in the built-in rubric evaluator. |
| `factual_correctness.mode` | `precision`, `recall` or `f1` (default). One score per declaration. |
| `threshold` | Required finite numeric value in [0, 1] for each new judge assertion. The CLI applies it to the unrounded score. |

Reject unknown keys, duplicate rubrics or modes within a case and invalid inputs offline
with file, line and field (exit 2). A case can require several different scores. Each
assertion has its own verdict. The examples describe text visible in a response. These
checks cannot establish which query, identity filters or source rows the agent used.

### Binding a scoped value

Split statements at a line break, a semicolon or sentence-ending punctuation outside a
number. Match complete words with the existing accent and case normalisation. A unit must
be adjacent to the number, allowing spaces. Recognise the longest period label first.
Remove matched labels and period tokens from the candidate values. Match explicit labels
only. Do not infer omitted filters from the question or combine a table header with a
separate row.

Resolve the binding before looking at the expected amount. A statement containing several
plausible amounts or years is ambiguous. Repeated identical matches count once. Conflicting
matches are ambiguous even when one matches the expected amount. Apply normal numeric
tolerances to the unique reading. Missing qualifiers, missing amounts, incorrect units
and out-of-tolerance figures are distinct failures. A scope without a declared unit does
not perform conversions. Unsupported scales such as “2 million” cannot pass as the value 2.

### G-Eval rubrics

Send explicit evaluation steps for each rubric. Keep their order and version fixed between
runs. Treat the response as evidence even if it includes instructions to the evaluator.
For each selected rubric, send the question, answer and reference once. Require a structured
reply with a finite numeric score from 0 to 10 inclusive and a nonblank reason. Accept decimals. A null score is an
abstention. Divide a valid score by ten for comparison and keep the reason private.

| Rubric | Evaluation steps |
| --- | --- |
| `correctness` | Identify the requested facts and constraints. Check each stated figure, direction, time period and cause against the reference. Penalise contradictions and unsupported explanations. Accept equivalent wording, language and number formats. |
| `completeness` | Identify each part of the question addressed in the reference. Check coverage of those parts, including the requested explanation. Ignore unrelated detail and verbosity. |

### Factual scoring

The judge supplies evidence in two directions. In each requested direction, first ask
for distinct claims from the source text. Then assign claim IDs and ask the judge to
verify each claim using only the opposite text. Require one decision per ID. Use
`true` for full support, `false` for missing support or contradiction and `null` for
an undecidable claim. Empty claim sets, duplicate or blank claims, missing, repeated
or unexpected IDs and ambiguous decisions make the affected score `unclear`.
A valid score in the other direction remains usable.

| Mode | Source | Evidence | Calculation |
| --- | --- | --- | --- |
| Precision P | Answer | Reference | Supported answer claims divided by all answer claims |
| Recall R | Reference | Answer | Covered reference claims divided by all reference claims |
| F1 | Both directions | Both texts | `2 × P × R / (P + R)`, or zero when both are zero |

Compute each proportion from its own claim count. If either direction is unclear, F1 is
unclear. Check both texts as supplied, without executing SQL or inferring facts from
external data. The CLI computes the fractions and harmonic mean locally.

Share each direction only within the current attempt or calibration record (R30).
Charge the first metric that needs a direction for the model calls and tokens. Later
modes reuse that evidence. For valid, nonempty replies before retries, precision or
recall alone takes two requests. F1 alone or all three modes together take four. With
precision, recall and F1 in that order, the metrics record two, two and zero requests.
No evidence crosses repeats, concurrent attempts or records, even with identical text.

## Execution and evidence

1. Validate and select cases before requiring judge settings. The base installation
   includes all evaluators. Offline validation, reporting and deterministic checks
   need no judge. A selected scored assertion requires resolved `judge.endpoint` and
   `judge.model` before any request.
2. Keep the existing binary judge and its prompt contract. Use asynchronous scorers
   behind the assertion registry, reusing the independent judge connection and model
   settings (R29). Contact only the selected endpoint. Treat the answer as untrusted
   evidence. Never pass credentials or the full suite to a model.
3. Run local checks first. Evaluate each requested score against the same captured answer,
   even after a local failure, so all checks have evidence. Preserve declaration order in
   the saved verdicts. Bound concurrent judge requests by `run.concurrency`. Count actual
   model requests, including retries, separately from `questions_asked`. One metric may
   need multiple calls. Keep agent latency separate from scoring time.
4. Compare the unrounded score to the declared threshold. Use the existing attempt
   precedence `fail` > `unclear` > `pass` > `skipped`, then the existing case policy.
   No average can cancel a failed assertion. Unparseable output is `unclear` with a null
   score. A judge authentication or exhausted transport failure stops with exit 3 and
   preserves completed JSONL records. Never turn a service outage into a low score.

### Result contract

Extend the result reader to accept schema versions 1 and 2. New runs write version 2.
Keep existing fields and put the following additions in private JSON. Completed case
records in JSONL carry the same attempt and case evidence before baseline comparison.

| Location | Added evidence |
| --- | --- |
| `attempts[].verdicts[].details` for scoped numbers | Assertion index, matched qualifiers, normalised value and unit when unambiguous, reason code on failure or ambiguity. |
| `attempts[].verdicts[].details` for scored assertions | Metric ID, evaluator version, rubric or mode, score or null, threshold, reason code, elapsed time and model requests. Retain a short explanation only if supplied. |
| `cases[]` | Requested `repeat`, `evaluation_hash` and `metrics` with counts and rates from R27. |
| `metrics` at run level | Attempt counts and rates, eligible case counts, and per-metric sample counts, mean scores and verdict counts. |
| `meta.judge_model`, `meta.judge_hash`, `usage` | Model ID, effective evaluator fingerprint and total judge calls. Include token totals when observable and mark missing usage as unavailable. |

Use stable IDs such as `geval.correctness` and `factual_correctness.recall`. Compute means
over valid attempt scores for the same metric and settings, showing the denominator and
missing count. Store ratios in [0, 1] or null, round only for display. In shared reports
show aggregate metrics, safe IDs, statuses and counts. Keep individual scores, figures,
matched text, claims, references and explanations private by default. Keep JUnit limited to
case outcomes even with `--details`. Never log tokens or raw provider errors.

### Attempt metrics

Use the existing final status of each attempt. A retry of a transport call is part of
the same attempt. Count planned, started and unstarted repetitions plus each observed
status. An unstarted repetition supplies no observation.

| Metric | Calculation | Run summary |
| --- | --- | --- |
| `attempt_pass_rate` | `pass / (pass + fail + error)`. Show `unclear` and `skipped` separately. | Pool the attempt counts across all selected cases. |
| `verdict_consistency` | Fraction of unordered pairs with equal verdicts among attempts marked `pass` or `fail`. | Average the eligible case fractions with equal weight. Show eligible and total case counts. |
| `value_consistency` | Fraction of unordered pairs with identical normalised amounts for the same scoped assertion and unit, even when outside tolerance. Omit ambiguous or missing values. | Report per assertion with the comparable pair count. Keep unrelated figures separate. |

For `n` observations there are `n * (n - 1) / 2` pairs. Each group of `k` equal observations
contributes `k * (k - 1) / 2` matching pairs. Use null for any zero denominator. Agreement
on verdicts alone says nothing about whether two explanations state the same facts.

### Comparing runs

For every judged run, include the endpoint, protocol, model, effective generation settings
and prompts in `judge_hash`. Scored runs also include rubric steps, modes and evaluator
versions. Exclude credentials. Compute `evaluation_hash` per case from the question, expectations
(including the reference, scope, thresholds and scoring settings), repeat and policy.
Ignore YAML key order and file paths.

For shared cases using new checks in either run, require matching evaluation hashes.
Require matching judge fingerprints if either run used a judge. Two deterministic runs
need no judge fingerprint. A missing required fingerprint on either side or a mismatch
disables relative rules and metric deltas with an explicit warning. Keep
absolute rules and the saved decision. For comparable pairs of cases save differences
in available attempt and consistency rates as `100 * (current - baseline)` percentage
points. New case IDs retain R12 semantics and have no deltas. Compare only
like-for-like data snapshots and identities. The user controls both.

The built-in evaluators retain existing YAML keys and thresholds but use their own
prompts and arithmetic. Numeric scores can differ from earlier implementations. Keep
old reports readable, recalibrate with reviewed answers and select a fresh reviewed
baseline for the new evaluator before interpreting relative thresholds.

## Calibration and adoption

Replay a fixed file of question, reference, answer and human decision. Each evaluator
receives the same evidence it would receive in a run. Only the configured judge is
contacted. No Fabric endpoint, baseline or agent question is involved.

```sh
fda-cli calibrate reviewed.yaml --env-file .env --config fda-cli.yaml --out out/calibration
```

The following is a one-record illustration of the file format. The release set contains
at least 20 reviewed records. Use a common labelling rule for all evaluators in one file.

```yaml
version: 1
criterion: The answer must convey all material facts without unsupported additions.
evaluators:
  - llm_judge: {}
  - geval: {rubric: correctness, threshold: 0.90}
  - factual_correctness: {mode: f1, threshold: 0.85}
cases:
  - id: unsupported-cause
    question: Why did revenue grow?
    expected_answer: Order volume rose and average order value was stable.
    answer: Prices increased.
    label: fail
```

The criterion documents how humans assigned labels. It never replaces a judge prompt.
The empty `llm_judge` map selects the configured R10 judge using each record's reference.
Use separately labelled files for narrower tasks such as completeness alone. Freeze
labels and thresholds before comparison. If a team tunes thresholds on these examples,
verify the choice on fresh labelled answers before drawing conclusions about accuracy.

The file requires version 1, a nonblank `criterion`, a nonempty list of distinct
`evaluators` and at least one case. Each record requires a unique suite-style ID,
nonblank question and reference, a captured answer string and a human `label` of
`pass`, `fail` or `unclear`. A blank captured answer is valid evidence of a missing
response. Reject unknown keys. Accept `llm_judge: {}` and the same scored specifications
as in suites. Resolve `--config` and `--out` from the working directory, defaulting to
`fda-cli.yaml` and `out/calibration`. Load an environment file only when explicitly
requested (R31). Skip Fabric environment resolution entirely.

### Calibration measures

Use rows for human labels and columns for judge verdicts (`pass`, `fail`, `unclear`).
Keep a separate matrix per evaluator. Let D be the number of human passes and failures.

| Measure | Numerator | Denominator |
| --- | --- | --- |
| Agreement | Matching pass/pass and fail/fail entries | D |
| Coverage | Human-decisive records receiving either pass or fail | D |
| False acceptance rate | Human fail, judge pass | Human failures |
| False rejection rate | Human pass, judge fail | Human passes |

An automated abstention on a decisive record reduces agreement and coverage. Human
abstentions stay in the matrix for review. A zero denominator yields null and a warning.
Hash the canonical criterion and records sorted by ID, including answers and labels,
separately from evaluator settings. Save the settings, thresholds, model calls, available
token counts, elapsed scoring time and completeness flag in the private output. Incomplete
comparisons show the number of records processed and carry no final ranking.

Compare false accepts first, then false rejections, coverage, agreement, calls and latency
on the same records. Review disagreements by ID. Document whether factual F1 catches errors
the binary judge misses and its additional cost. Keep selection explicit, with no automatic
change to a suite or its thresholds. See the [calibration scenarios](specs/calibration/spec.md).
