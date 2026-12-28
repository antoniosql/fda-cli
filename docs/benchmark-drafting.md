# Draft and review a benchmark

Use `fda-cli benchmark` to turn a local KPI definition or a recurring question into
two proposed phrasings and scoped numeric checks. A data owner verifies the figures
and chooses the cases to export. The commands leave the published agent, saved
baselines and existing suites alone.

## Try the fictional revenue example

From the repository root, create a private review file and inspect the proposals.
Keep the input and draft outside your suite directory. The review command displays
private questions, amounts and source references in your terminal.

```bash
fda-cli benchmark draft examples/benchmark/revenue.yaml --out out/review.yaml
fda-cli benchmark review out/review.yaml
```

In the [example input](../examples/benchmark/revenue.yaml), Finance's Q2 report
lists EUR 10,000,000 across all markets in row 7. Check that both phrasings ask for
the originally reported **net** revenue in Q2 2025, in euros. Edit the wording in
`out/review.yaml` if needed and run `review` again. The extract has no breakdown by
country, so neither Spain question has a verified figure.

After checking the report, record each decision separately.

```bash
fda-cli benchmark review out/review.yaml --approve q2-revenue
fda-cli benchmark review out/review.yaml --approve q2-revenue-alt
fda-cli benchmark review out/review.yaml --defer q2-spain
fda-cli benchmark review out/review.yaml --reject q2-spain-alt
fda-cli benchmark export out/review.yaml --out out/revenue.yaml
fda-cli validate out/revenue.yaml
```

The new version 1 suite contains two cases for one business question. Each uses
the verified value with a [scoped numeric check](analytical-evaluation.md).
An export with no verified approvals, duplicate IDs or an existing destination
returns exit code 2. Export checks the suite offline and keeps the private review
file separate. Validate the entire suite directory after adding the new file to
catch ID collisions with other files.

## Compare approved paraphrases

If you verified that each original and its `-alt` question ask for the same
figure in the same language, confirm the ID pairs and language at export.

```bash
fda-cli benchmark export out/review.yaml --group-paraphrases en --out out/paired.yaml
```

The two approved revenue questions now share
`consistency: {group: q2-revenue, language: en}`. A lone approval stays ungrouped.
Both questions must be distinct and use compatible checks and the same revision.
The option applies one language tag to all pairs. Omit it for mixed languages
or hand-edited IDs that no longer identify pairs. You can label the cases
individually in the exported suite. See [how to compare the answers](variant-consistency.md).

## Prepare your own material

- Set `version: 1` and name the `agent` that will eventually run the suite.
- Add one item under `requests` per business question. Give it a stable kebab-case
  `id` and a numeric `scope` with a `metric`. Include the applicable `period`, `unit`,
  `filters` and reporting `revision`. A `definition` records the KPI's meaning.
  Supply a `question` to keep an existing phrasing or let the English template
  propose one. Reserve the `-alt` suffix for its paraphrase.
- Copy each selected report row into `evidence` with a traceable `source`, a
  finite numeric `value`, its own `scope` and the applicable `revision`. Match the
  metric, period, unit, set of filter labels and revision exactly. Quote year-only
  periods such as `"2025"`. The optional scope `locale` controls answer parsing.
- Use an independently verified report. The owner is responsible for its
  provenance and for confirming that the question means what the check tests.
  A model suggestion or an answer from the agent cannot establish the figure.

## Make corrections

Edit the draft's `candidates` to change a question, scope, revision or tolerance
(`numeric.abs_tol` or `numeric.rel_tol`). Update the draft's `evidence` with any new
verified rows. Missing or conflicting values block approval even with a tolerance.
Either resolve the discrepancy against a trusted source or leave the case out.

Use `--approve` to confirm that you checked the current question, check and answer.
Review and export recompute a fingerprint of each approved case and its supporting
rows. An edit makes the affected case pending again. A shared evidence correction
can affect both phrasings. Recheck and approve each one separately. The fingerprint
detects edits, so protect the draft and restrict write access to reviewers.

The suite contains fixed values. An updated source report requires another review.
The draft's `revision` is a label for matching rows during review.

## Optional model paraphrases

By default all drafting is local. For a model-generated alternative, explicitly
pass `--use-model` and configure the [independent judge connection](local-evaluation.md).

```bash
fda-cli benchmark draft examples/benchmark/revenue.yaml --out out/model-review.yaml --use-model --config fda-cli.yaml
```

The CLI sends each primary question and its KPI definition to the configured model.
Review those fields for sensitive details first. Report rows and Fabric credentials
stay out of the request. The model can only propose wording. A malformed response
or service failure returns exit code 3 and leaves the draft unwritten.

## Measure owner effort

The example demonstrates the workflow. A timed data-owner pilot is still pending.
For each reviewer, match two sets of questions by metric, filter and reporting
period. Prepare one manually and one with assistance. Alternate assignments across
reviewers. Verify both suites against the same independent evidence.

Record active minutes for source preparation, drafting, verification and corrections,
including rejected proposals. Track model wait time and engineering work separately.
For each method, report the sample size, total active minutes, accepted cases,
minutes per accepted case, distinct questions covered, paraphrases, incorrect
checks and unresolved cases. Leave the per-case figure undefined if none were accepted.
