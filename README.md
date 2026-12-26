# fda-cli

**Test, evaluate and improve your Microsoft Fabric Data Agents.**

Define questions in YAML, check analytical answers, measure how often they vary and compare
a new run with one you trust. Run the CLI from your terminal against a **published agent**
through its MCP endpoint.

**Pre-alpha · v0.1 in development.** [Open verification tasks](openspec/changes/add-core-evaluation/tasks.md)
include service principal access and resuming long-running tasks. The examples use fictional data.

## Install

Use Python 3.11+ and pip from your chosen Python environment. Run this once from the
source directory. The package includes all scorers and installs the `fda-cli` command.

```sh
python -m pip install .
fda-cli --version
```

The command works from any directory when the environment's scripts are on your
`PATH`. If you installed into a virtual environment, activate it in each new terminal.
For distribution, run `python -m pip wheel . --no-deps --wheel-dir dist` and install the
resulting `.whl` with `python -m pip install path/to/file.whl`.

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

## Evaluate a published agent

Adapt the question and expected value to a known snapshot of your data. The
[example configuration](examples/quickstart/fda-cli.yaml) uses `sales` and `local` as
labels for the agent and environment. You can choose your own labels in your configuration.
Sign in with `az login`. Copy [`.env.example`](.env.example) to `.env` in the project root
if needed. Uncomment and fill in `FDA_CLI_WORKSPACE_ID` and `FDA_CLI_SALES_AGENT_ID` using
the [published agent's MCP URL](docs/local-evaluation.md#point-the-cli-at-a-published-agent).
The CLI builds the endpoint from these two IDs. Leave the judge settings commented for
this first test. If the variables are already set in your shell, omit `--env-file .env`.

```sh
fda-cli run --env-file .env --config examples/quickstart/fda-cli.yaml --agent sales --env local --tags kpi --out out/first
```

The `kpi` case uses numeric and latency checks. The CLI reuses a healthy MCP session
across questions and sends each question without prior turns. The full suite also
checks refusals and includes an optional LLM judge that requires
[additional configuration](docs/local-evaluation.md#use-a-judge).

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
| `validate` | Check files offline and warn about unsupported query checks or prior turns |
| `import` | Convert a CSV containing `question` and `expected_answer` into YAML |
| `run` | Evaluate selected cases and apply configured thresholds |
| `calibrate` | Compare judges against a local labelled file without asking Fabric |
| `report` | Render Markdown or JUnit from saved results offline |
| `baseline update` | Save a reviewed run as the local reference for an agent |

Each completed evaluation writes `results.json`, incremental `results.jsonl`, `report.md`
and `junit.xml`. **Keep JSON files and baselines private.** They include the evaluated
`answer` and preserve the original `raw_answer` when the CLI separates a
[verified CSV export notice](docs/local-evaluation.md#fabric-csv-notices).
Markdown omits answer excerpts by default and JUnit always omits them.

Set `run.max_questions` high enough for every selected repetition. A case that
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
