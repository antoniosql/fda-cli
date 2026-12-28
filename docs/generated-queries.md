# Check generated SQL, DAX and KQL

A correct count can come from the wrong table. For the [19 fictional orders](../tests/live/fda_orders.csv),
the current and archived tables could have the same size. This example checks
the count, looks for the expected table and rejects the archive.

```yaml
expect:
  - numeric: {value: 19, pick: first}
  - query_contains: {language: sql, values: [FROM, fda_orders]}
  - query_not_contains: fda_orders_archive
```

The CLI checks query text supplied with the final answer in memory. It never
runs that text, fetches linked resources or spends additional questions.
`reference_query` is author metadata. [Dynamic references](dynamic-references.md)
use a separate catalog of reviewed queries to obtain expected figures.
Neither supplies evidence for these checks.

## Try one source

Validate all three [example cases](../examples/queries/suite.yaml) offline.
Warnings identify the cases that need query evidence. A valid suite exits 0.

```sh
fda-cli validate --config examples/queries/fda-cli.yaml
```

For a live check, adapt the table and count to a published agent, sign in
with Azure CLI and set `FDA_CLI_WORKSPACE_ID` and `FDA_CLI_SALES_AGENT_ID` in
your local `.env`. Choose one tag matching your source. The command below
asks one question. Use `dax` for a semantic model or `kql` for Eventhouse.

```sh
fda-cli run --config examples/queries/fda-cli.yaml --env-file .env --agent sales --env lab --tags sql --out out/queries
fda-cli report out/queries/results.json --out out/queries/review.md
```

The [example configuration](../examples/queries/fda-cli.yaml) makes both a
failed critical case and missing query evidence fail the run.

| Answer | Query evidence | Evaluated | Passed | Failed | Skipped | Exit |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| 19 | SQL reads `fda_orders` | 2 | 2 | 0 | 0 | 0 |
| 19 | SQL reads `fda_orders_archive` | 2 | 1 | 1 | 0 | 1 |
| 19 | Only a CSV attachment | 0 | 0 | 0 | 2 | 1 |

These are expected outcomes for the example with no baseline. The counts
cover only query checks. The answer has its own verdict.

## Choose fragments

Both checks accept one string, a list of strings or an object with a nonempty
`values` list. Whitespace runs collapse to one space. Accents and case are
ignored by default. Set `case_sensitive: true` to preserve case.

- `query_contains` defaults to `mode: all`. At least one query must contain
  all the fragments. `mode: any` accepts any one of them.
- `query_not_contains` defaults to `mode: any`. A single forbidden fragment
  in any eligible query fails the check. With `mode: all`, all forbidden
  fragments must occur together in the same query to fail.
- Omit `language` to consider all queries. Use `sql`, `dax` or `kql` to
  restrict the check. Missing language labels make a filtered check ineligible.

Matching uses literal substrings. For example, `fda_orders` also matches
`fda_orders_archive`. The second check catches that mistake. Comments and
quoted strings can match too. Use these checks as regression tests. They
cannot establish that a statement is safe to execute or enforce permissions.

## What counts as evidence

The [public example from the Fabric team](https://github.com/microsoft/vscode/issues/326376)
shows DAX in numbered embedded MCP resources alongside an answer and CSV.
The [earlier lab sample](live-validation.md#observed-fabric-behaviour) contained
no query. Local contract tests use synthetic responses. SQL and KQL resource
variants and the structured format below still need confirmation on a live agent.

| Embedded textual resource | Accepted MIME types |
| --- | --- |
| `file:///query-1.sql` | `text/x-sql`, `application/sql`, `text/sql`, `text/x-tsql` |
| `file:///query-1.dax` | `text/x-dax`, `text/dax` |
| `file:///query-1.kql` | `text/x-kql`, `text/kql`, `text/x-kusto` |

The file number is a positive integer. The adapter also accepts explicit
query records in `structuredContent.steps` for compatible tools. A record
uses `kind` or `type` set to `query`, exactly one of `content`, `text` or
`query` for the statement, and an optional `language`.

```json
{"steps": [{"kind": "query", "language": "kql", "content": "fda_orders | count"}]}
```

The CLI ignores prose, CSV rows, resource titles and tool inputs as sources
of queries. It separates [MCP structured result copies](https://modelcontextprotocol.io/specification/2025-11-25/server/tools#structured-content)
from the answer before evaluating it or sending it to a judge. A conversation
uses only the final turn's queries. An accepted task uses its retrieved result.

## Interpret skipped checks and comparisons

Absent, unusable or conflicting evidence skips both checks. A filter with no
eligible query also skips that check. Query-only attempts then show `skipped`.
Independent answer checks can still pass. Set `gate.fail_on_missing_query: true`
to return 1 for any skipped query check, even on a passing case. It defaults
to `false`. Configure the usual [thresholds](local-evaluation.md) for failed checks.

Terminal and Markdown summaries identify cases with skips. JSON and JSONL
store verdicts with safe reasons and query counts. `metrics.query_checks` and
JUnit `query_checks.*` properties count individual assertions across attempts
at case and run level. The CLI keeps query evidence and matched fragments out
of reports, including detailed Markdown. Treat saved answers as private.
Offline reporting retains the original gate decision.

Relative comparisons require matching questions and evaluators plus complete
query verdicts for every attempt on both sides. A skipped check or legacy run
without this information excludes that pair from regressions, rate changes and
p95 comparisons. Other compatible cases remain eligible. A different generated
query can cause a regression even when the final answer stays the same.
