# Compare paraphrases and languages

Would a Spanish-speaking colleague get the same revenue figure as someone who
asked in English? Give each wording its own test case. Use the same
`consistency.group` for equivalent questions and set `consistency.language`
on each one. The CLI compares answers collected in a single agent run.

## Try the bilingual example

The [suite](../examples/consistency/suite.yaml) uses fictional data. Its two
English questions and one Spanish translation all expect EUR 100 for 2025
with a tolerance of EUR 1. Here is the Spanish case.

```yaml
- id: revenue-es
  question: ¿Cuáles fueron nuestros ingresos en euros en 2025?
  tags: [spanish]
  consistency: {group: annual-revenue, language: es-ES}
  expect:
    - numeric:
        scope: {metric: ingresos, period: "2025", unit: EUR, locale: es-ES}
        value: 100
        abs_tol: 1
```

Validate the complete example offline from the project root.

```sh
fda-cli validate --config examples/consistency/fda-cli.yaml
```

For a live evaluation, adapt the questions and checks to your data and set
`FDA_CLI_WORKSPACE_ID` and `FDA_CLI_SALES_AGENT_ID` for your published agent.
See the [local evaluation guide](local-evaluation.md) for authentication.

```sh
fda-cli run --agent sales --env local --config examples/consistency/fda-cli.yaml
```

Suppose the answers are `Revenue 2025 EUR 100`, `Revenue 2025 EUR 100.00`
and `Ingresos 2025 EUR 101,00`. All three pass. The English pair agrees on
the number. Each comparison with the Spanish case differs by one euro.
The Markdown report shows the following counts.

| Question pairs | Selected | Matching verdicts | Matching values |
| --- | ---: | ---: | ---: |
| Paraphrases | 1 | 100.0% (1/1) | 100.0% (1/1) |
| Translations | 2 | 100.0% (2/2) | 0.0% (0/2) |

The [example configuration](../examples/consistency/fda-cli.yaml) enables
the following rule, so this run exits 1 even with a 100% pass rate.

```yaml
gate:
  fail_on_inconsistent: true
```

The default is `false`. When enabled, a disagreement in either measure fails
the run. Missing evidence alone cannot trigger the rule. Budget, critical case
and baseline rules still apply. Group membership and language alone do not
change the evaluation fingerprint used for baseline comparisons.

## Choose comparable questions

- Review the meaning of each question and its checks yourself. The CLI does
  not translate questions or infer equivalence. You can also [group approved
  benchmark pairs](benchmark-drafting.md#compare-approved-paraphrases) on export.
- Use a stable group ID such as `annual-revenue` and a two- or three-letter
  language code, optionally followed by a script and a region. Examples include
  `en`, `en-US`, `es-419` and `zh-Hant-TW`. The primary language determines
  the pair type, so `en` and `en-US` count as paraphrases. Set `locale` on
  the check separately to control number parsing.
- Each group needs at least two distinct questions for the same agent.
  For [conversations](conversations.md) the CLI considers the full sequence
  of user questions and compares only final answers. Groups can span files.
  Keep the same source, policy, ordered assertion kinds,
  quantitative targets, units, periods, tolerances and reference selections.
  Translate labels such as `revenue` and `ingresos` for fixed expectations.
  Check that translated labels and filters refer to the same business concepts.
- Specify `unit` when comparing quantities. The parser recognises common currency
  codes, but it cannot infer every unit from prose. With no detected unit on
  either side, the comparison treats both numbers as unitless. There is no
  conversion between currencies or scales.
- For [versioned](versioned-references.md) or [dynamic](dynamic-references.md)
  references keep the business scope identical across languages. Only the
  parsing locale and filter order may vary. Each group reuses existing evidence.
  Comparing questions adds no target, reference or judge calls.
- The loader validates groups before applying tag and severity filters. Only
  selected members enter the report. With `--tags spanish` the example runs
  one case, so there is no selected pair.

## Interpret the results

Every pair counts once, even when one case has more repetitions. Overall rates
pool eligible pairs across groups. Larger groups contribute more pairs.

- **Verdict agreement** requires every planned attempt of each case to finish
  with the same decisive outcome for that case. Two stable failures agree and
  remain failures. A match on free-text checks tells you that the checks
  reached the same verdict. It cannot establish that the answers mean the same thing.
- **Value agreement** compares the complete set of observed readings by check
  position for verdict-eligible pairs. Scoped `numeric`, `numeric_range`,
  `percentage_change`, `table_cell` and `date_interval` contribute readings.
  Normalised numbers and calendar intervals must match exactly. Tolerance only
  affects the case verdict. Other checks contribute to verdicts alone.
- **Coverage** uses a separate denominator for each measure. Errors, unclear
  or skipped attempts, partial runs and unstable verdicts exclude the pair.
  Missing readings, changing figures or different units exclude only the
  value comparison. A zero denominator appears as `n/a (0/0)` and a JSON
  rate of `null`. Check the listed IDs and reasons before interpreting a rate.

The terminal and Markdown name conflicting cases. JUnit preserves each case's
status and records group, language and any conflicting peers as properties.
Keep `results.json` and `results.jsonl` private. Both include case metadata.
In `results.json`, `metrics.consistency` contains `paraphrases` and `translations`
totals, plus `groups` with members, counts and individual `comparisons`.
Use `fda-cli report out/results.json` to replay the saved decision offline.
