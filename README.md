# fda-cli

**Test, evaluate and improve your Microsoft Fabric Data Agents.**

Define questions in YAML, check analytical answers, measure how often they vary and compare
a new run with one you trust. Run the CLI from your terminal against a **published agent**
through its MCP endpoint.

**v0.2.0.dev8 · In development.** This checkout adds
[benchmark timing and quality comparisons](docs/benchmark-pilot.md),
[checks on generated SQL, DAX and KQL](docs/generated-queries.md),
[conversations and follow-up questions](docs/conversations.md),
[response time comparisons and MCP task recovery](docs/performance-and-recovery.md),
[identity and RLS comparisons](docs/identity-comparison.md),
[consistency across paraphrases and languages](docs/variant-consistency.md),
[dynamic SQL, DAX and KQL references](docs/dynamic-references.md),
[analytical checks](docs/analytical-evaluation.md#check-rankings-and-table-cells),
[benchmark drafting and review](docs/benchmark-drafting.md) and
[versioned numeric references](docs/versioned-references.md). The data-owner
timing pilot is still pending. The examples use fictional data.

**v0.1.0rc2 · Previous release candidate.** The [service principal smoke test](docs/live-validation.md#service-principal-smoke-test-on-2026-12-27)
passed with a client secret. The [first-run timing check](openspec/changes/add-core-evaluation/tasks.md#6-release)
on a fresh machine is still open.

## Install

Use Python 3.11+ and pip. From the directory containing the development wheel, run
the following commands. The wheel includes all scorers and starter files.

```sh
python -m pip install ./fda_cli-0.2.0.dev8-py3-none-any.whl
fda-cli --version
```

For a source checkout, use `python -m pip install .` at the repository root.
The command works from any directory when the environment's scripts are on your
`PATH`. If you installed into a virtual environment, activate it in each new terminal.
See the [release checks](docs/release.md) to build and verify both distributions.

## Start a project from the installed CLI

Run these commands from any directory. The first three work offline.

```sh
fda-cli init my-agent
cd my-agent
fda-cli validate
```

The command creates `.env.example`, `fda-cli.yaml` and
`tests/agents/sales/core.yaml`. Omit the directory to initialise the current folder.
Existing files are preserved. Copy `.env.example` to `.env` and fill in the
workspace and agent IDs from the published agent's MCP URL. Replace the sample
question and expected value in `core.yaml` with a known result from your data.
Update the metric, period and unit in `numeric.scope` to match the new answer.
Remove `scope` if you only need to check the number.
Keep `.env`, `out/` and `.fda-cli/baselines/` out of version control.

The starter uses your Azure CLI session by default. For unattended runs, follow
the [service principal requirements and setup](docs/local-evaluation.md#use-a-service-principal)
and skip `az login`. The application needs access to the agent and its data sources.

```sh
az login
fda-cli run --env-file .env --agent sales --env local
```

Open `out/report.md` to see the result. This check uses no judge. The remaining
examples below use the larger sample project in the source repository.

## Try it without Fabric

From this source directory, validate the [sample suite](examples/quickstart/tests/agents/sales/core.yaml)
and inspect a simulated run.

```sh
fda-cli validate --config examples/quickstart/fda-cli.yaml
fda-cli report examples/quickstart/sample-results.json
```

The example asks the same question three times. Two answers pass and one fails. With
`policy: majority`, the case passes and the report flags it as **unstable**. The attempt
pass rate is 2/3. Only one of the three possible pairs of verdicts agrees. Use
`--details` to inspect the failed check on your own machine.

```yaml
version: 1
agent: sales
cases:
  - id: sales-total-2025
    question: "What was the total revenue in 2025?"
    tags: [sales, kpi]
    severity: critical
    repeat: 3
    policy: majority
    expect:
      - numeric: { value: 1234567.89, rel_tol: 0.001, scope: {unit: EUR} }
      - max_latency_s: 60
```

## Prepare and verify a benchmark

Start with a [KPI and a report row](examples/benchmark/revenue.yaml). Inspect the
draft locally and [approve verified cases before exporting](docs/benchmark-drafting.md).
Only `--use-model` sends wording and KPI definitions to a model.

```sh
fda-cli benchmark draft examples/benchmark/revenue.yaml --out out/review.yaml
fda-cli benchmark review out/review.yaml
```

Compare the effort of preparing a benchmark manually and with assistance.
The [synthetic exercise](docs/benchmark-pilot.md) checks both sets of suites
against the same independent figures and reports time, accuracy and coverage.
Use a new output directory for each comparison.

```sh
fda-cli benchmark pilot examples/benchmark/pilot/pilot.yaml --out out/pilot
```

For figures that can change after publication, add `numeric.reference` to a
scoped check. Select `original`, `latest` or `as_of` from an independent
[approval history](docs/versioned-references.md). Validate the example offline,
then supply the same `--references` option to `run` with your own trusted data.

```sh
fda-cli validate --config examples/revisions/fda-cli.yaml --references examples/revisions/september.yaml
```

For a current figure, use `selection: query` and a separate [reviewed catalog](examples/dynamic/queries.yaml).
The CLI can read one number from a Fabric SQL endpoint, a semantic model or an
Eventhouse. See [permissions and supported queries](docs/dynamic-references.md).
Check all three examples offline without a database driver or credentials.

```sh
fda-cli validate --config examples/dynamic/fda-cli.yaml --reference-queries examples/dynamic/queries.yaml
```

## Check the query behind an answer

Use `query_contains` and `query_not_contains` to check fragments of
[generated SQL, DAX or KQL](docs/generated-queries.md) supplied in the MCP result.
For example, check both the reported order count and the table the agent queried.
With no usable query, both checks are skipped. The [example](examples/queries/suite.yaml)
enables `gate.fail_on_missing_query` in its [configuration](examples/queries/fda-cli.yaml)
so the run exits with code 1 if a query check is skipped.

```sh
fda-cli validate --config examples/queries/fda-cli.yaml
```

## Compare paraphrases and languages

Give equivalent questions a common `consistency.group` and set `consistency.language`
on each case. The [English and Spanish example](examples/consistency/suite.yaml)
compares two English phrasings with one translation. A difference of one euro can
pass every check and still show up in the [value comparison](docs/variant-consistency.md).
Enable `gate.fail_on_inconsistent` to make a disagreement fail the run.

```sh
fda-cli validate --config examples/consistency/fda-cli.yaml
```

## Compare identities and row-level security

Validate the [lab comparison](tests/live/identities.yaml) without signing in.

```sh
fda-cli identities validate tests/live/identities.yaml --config tests/live/fda-cli.yaml
```

The plan checks four questions under two identities. An unrestricted reader
should see 19 orders and a Spain-only reader should see 9. Both should get
the same Spanish revenue. See [setting up the comparison](docs/identity-comparison.md)
to configure independent credentials, review the source count and run the test.

## Evaluate a published agent

Adapt the question and expected value to a known snapshot of your data. The
[example configuration](examples/quickstart/fda-cli.yaml) uses `sales` and `local` as
labels for the agent and environment. You can choose your own labels in your configuration.
Sign in with `az login` or [configure a service principal](docs/local-evaluation.md#use-a-service-principal).
Copy [`.env.example`](.env.example) to `.env` in the project root
if needed. Uncomment and fill in `FDA_CLI_WORKSPACE_ID` and `FDA_CLI_SALES_AGENT_ID` using
the [published agent's MCP URL](docs/local-evaluation.md#point-the-cli-at-a-published-agent).
The CLI builds the endpoint from these two IDs. Leave the judge settings commented for
this first test. If the variables are already set in your shell, omit `--env-file .env`.

```sh
fda-cli run --env-file .env --config examples/quickstart/fda-cli.yaml --agent sales --env local --tags kpi --out out/first
```

The `kpi` case uses numeric and latency checks. The CLI reuses a healthy MCP session
across questions. Each attempt starts with an empty history. The full suite also
checks refusals and includes an optional LLM judge that requires
[additional configuration](docs/local-evaluation.md#use-a-judge).

For a [follow-up](docs/conversations.md), list the previous user questions in
`turns` and put the final question in `question`. The CLI asks each in order and
checks the final answer. The [Spanish example](examples/conversations/suite.yaml)
compares a three-question conversation with the same request in a single question.

The report shows response time percentiles, missing timings and the five slowest
cases. You can [set p95 limits](docs/performance-and-recovery.md) for a run or
for an increase over a baseline. If the endpoint supports MCP tasks and returns
a task ID, the CLI can recover interrupted work during the same run. Live Fabric
support for this protocol still needs verification.

Open `out/first/report.md` to inspect the attempts. Once you have reviewed a run, you can
save it as a reference and repeat the same test after changing the published agent.

```sh
fda-cli baseline update --config examples/quickstart/fda-cli.yaml --from out/first/results.json
fda-cli run --env-file .env --config examples/quickstart/fda-cli.yaml --agent sales --env local --tags kpi --out out/second
```

The first run works without a baseline. To compare with any saved run once, pass
`--baseline path/to/results.json`. Only `baseline update` replaces the saved reference.

## Check a figure or an explanation

Use `numeric.scope` to associate an amount with a metric, period, unit and filters
in one statement. The following check rejects the same amount reported for 2024.

```yaml
expect:
  - numeric:
      value: 1234567.89
      abs_tol: 0.01
      scope: {metric: revenue, period: "2025", unit: EUR, filters: [online]}
```

For answers that need a judge, [choose a hosted or local model](docs/local-evaluation.md#use-a-judge).
Set `FDA_CLI_JUDGE_ENDPOINT` to the full request URL and `FDA_CLI_JUDGE_MODEL` to the model
ID. Set `FDA_CLI_JUDGE_API_KEY` only for bearer authentication. The CLI recognises
Responses (`/responses`) and native Ollama chat (`/api/chat`) by URL and uses Chat
Completions for other paths. Set `judge.protocol` explicitly for a custom gateway.
Calibration runs independently of Fabric sign-in.

Use the [analytical suite](examples/analytical/suite.yaml) to catch a ranking in the
wrong order or an amount under the wrong year. It also checks exact sets, numeric
ranges, percentage changes and date intervals. All six checks run without a judge.

The [scoring guide](docs/analytical-evaluation.md) covers built-in rubrics for correctness
and completeness, factual precision, recall and F1. The judge assesses the evidence and
the CLI calculates the scores. Calibration sends records to that judge and consumes
model capacity. Review the synthetic labels first.

```sh
fda-cli calibrate --env-file .env examples/quickstart/calibration.yaml --config examples/quickstart/fda-cli.yaml --out out/calibration
```

## Commands and results

| Command | Purpose |
| --- | --- |
| `init [directory]` | Create a first suite, configuration and environment template offline |
| `validate` | Check files offline, flag checks that need generated queries and show conversation costs |
| `import` | Convert a CSV containing `question` and `expected_answer` into YAML |
| `benchmark draft`, `review`, `export` | Propose, verify and export scoped numeric cases into a new suite |
| `benchmark time`, `pilot` | Record preparation time and compare manual and assisted suites offline |
| `run` | Evaluate selected cases and apply configured thresholds |
| `identities validate`, `run`, `report` | Compare source visibility and agent answers across isolated profiles |
| `calibrate` | Compare judges against a local labelled file without asking Fabric |
| `report` | Render Markdown or JUnit from saved results offline |
| `baseline update` | Save a reviewed run as the local reference for an agent |

Each completed evaluation writes `results.json`, incremental `results.jsonl`, `report.md`
and `junit.xml`. **Keep JSON files and baselines private.** They include the evaluated
`answer` and preserve the original `raw_answer` when the CLI separates a
[verified CSV export notice](docs/local-evaluation.md#fabric-csv-notices).
Markdown omits answer excerpts by default and JUnit always omits them.

Set `run.max_questions` high enough for every question in each selected repetition.
Two prior turns and a final question repeated twice cost six questions. A case that
receives only two of three attempts is `incomplete` even if both pass. A budget
shortfall makes the run exit 1. See [attempt budgets and recovery](docs/local-evaluation.md#attempt-budgets-and-recovery).

The `run` exit codes are `0` for thresholds met, `1` for a threshold or budget failure,
`2` for invalid configuration or input and `3` for an infrastructure failure.
You can use the same commands, output files and exit codes in your own scripts.

## More information

- [Local evaluation guide](docs/local-evaluation.md) · credentials, assertions, baselines and reports
- [Live validation plan](docs/live-validation.md) · frozen dataset, 30 core cases, access checks and judge calibration
- [Product specification](docs/specification.md) · [Roadmap](docs/roadmap.md)
- [Core tasks](openspec/changes/add-core-evaluation/tasks.md) · [Evaluation tasks](openspec/changes/add-evaluation-metrics/tasks.md)
- [Contributing](CONTRIBUTING.md) · [Development commands](AGENTS.md#commands) · [MIT license](LICENSE)
