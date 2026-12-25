# Evaluate a Fabric Data Agent from your terminal

This walkthrough uses a [sample suite with fictional sales data](../examples/quickstart/).
[Install the CLI](../README.md#install) once. Run the examples below from the directory
containing `pyproject.toml` so their relative paths point to the sample files.

## Explore a result offline

```sh
fda-cli validate --config examples/quickstart/fda-cli.yaml
fda-cli report examples/quickstart/sample-results.json
fda-cli report examples/quickstart/sample-results.json --details
```

Validation checks all four cases. The simulated result contains just the revenue case.
Attempts one and three match the expected amount. Attempt two returns €980,000.
The case passes under `majority` and is flagged as unstable. The pass rate is 100%
because it counts **cases**, while the attempts column shows the variation within a case.

Use `--details` privately. It adds answer excerpts and failure details to Markdown.
The default report identifies the failed checks. JSON and JSONL retain full answers.

## Point the CLI at a published agent

The [configuration](../examples/quickstart/fda-cli.yaml) maps the logical agent `sales`
and environment `local` to an existing workspace and agent. Choose an identity that can
access both the agent and its data sources. Use the same identity when comparing results
unless you intend to test a permissions change.

In the published agent, open **Settings → Model Context Protocol**. Find the two IDs
in the server URL. The CLI reconstructs this URL from the IDs in your configuration.

```text
https://api.fabric.microsoft.com/v1/mcp/workspaces/{workspace_id}/dataagents/{data_agent_id}/agent
```

From the project root, copy [`.env.example`](../.env.example) once. Run the following in
PowerShell, then edit `.env`. In Bash, use `test -e .env || cp .env.example .env` and `az login`.

```powershell
if (-not (Test-Path -LiteralPath .env)) {
    Copy-Item -LiteralPath .env.example -Destination .env
}
az login
```

Remove the leading `# ` from the settings you use and enter the values after `=`.
Start with just the two Fabric IDs. The [live lab](../tests/live/fda-cli.yaml) and
the quickstart use the same names. Check the target when switching between them.

| Variable | Value | Used for |
| --- | --- | --- |
| `FDA_CLI_WORKSPACE_ID` | ID after `/workspaces/` | Fabric runs |
| `FDA_CLI_SALES_AGENT_ID` | ID after `/dataagents/` | Fabric runs |
| `FDA_CLI_JUDGE_ENDPOINT` | Full chat request URL, including its path | Judge checks and calibration |
| `FDA_CLI_JUDGE_MODEL` | Model ID accepted by the server | Judge checks and calibration |
| `FDA_CLI_JUDGE_API_KEY` | Optional bearer key supplied privately | Judge servers requiring authentication |

`fda-cli run --env-file .env` loads the file for that command. Existing shell values take
precedence. The CLI expands `${NAME}` in YAML from the process environment. It never
searches for a file itself. With shell variables alone, omit `--env-file .env`.
`--env local` selects the named environment in YAML. Offline `validate` checks the
suite and configuration structure without requiring the IDs or testing connectivity.
Use UTF-8 and literal `NAME=value` entries in the file. The CLI accepts quoted values and
comments. It does not expand variables inside that file. Missing or malformed files
return exit 2 without printing their contents.

Keep `.env` local. Git ignores it. The example uses `auth.method: default`. To select the
Azure CLI session specifically, set `auth.method: cli`. For unattended runs, supply
`service_principal` credentials through the process environment or your secret manager.
Keep keys and tokens out of YAML and version control.

## Write a useful check

Adapt [the suite](../examples/quickstart/tests/agents/sales/core.yaml) to your data before
spending Fabric capacity. Start with a question that has one verifiable answer, such as a
total for a closed reporting period. Give the case a stable ID for future comparisons.

| What to verify | Example assertion | Interpretation |
| --- | --- | --- |
| A number | `numeric: {value: 2500, abs_tol: 1}` | A parsed number is within one unit of 2500 |
| A relative tolerance | `numeric: {value: 2500, rel_tol: 0.01}` | Allows about 1% variation |
| Required text | `contains: ["online", "revenue"]` | Both strings occur, ignoring accents and case by default |
| Excluded text | `not_contains: {values: ["A", "B"], mode: any}` | Neither string may occur |
| A pattern | `regex: '(?i)Q4 2025'` | Python regular expression with explicit case folding |
| A refusal | `refusal: true` | English patterns first, then a configured judge if needed |
| Response time | `max_latency_s: 60` | The measured response arrives within 60 seconds |

`numeric` accepts European and US number formats. By default any matching number can pass.
Use [scoped numeric checks](analytical-evaluation.md#bind-an-amount-to-its-context) when
the same answer includes several periods, markets or units. A scoped check requires the
requested labels and amount in one statement. `pick` is available only on unscoped checks.

The example's `reference_query` records how the expected value was obtained. **The CLI
does not execute that SQL.** The current MCP adapter returns text without the generated
query. A `query_*` assertion is skipped when query steps are unavailable.

## Run a small suite

```sh
fda-cli run --env-file .env --config examples/quickstart/fda-cli.yaml --agent sales --env local --tags kpi --out out/first
```

This sends three questions to the published endpoint, with no judge required. An edit
to a local agent definition or a draft becomes testable over MCP only after you publish
the intended version using your usual process.

Use `--tags` and `--severity` together to narrow the selection. For example,
`--tags sales --severity critical` selects critical sales cases. The default concurrency is 2. Allow
enough `run.max_questions` for the sum of all selected `repeat` values.

## Compare two runs

Review `out/first/report.md` and inspect the underlying `results.json` privately.
For a one-time comparison after an agent change, keep the same cases, filters, data
snapshot and judge settings, then choose a separate output directory.

```sh
fda-cli run --env-file .env --config examples/quickstart/fda-cli.yaml --agent sales --env local --tags kpi --baseline out/first/results.json --out out/second
```

To reuse a reviewed reference, save it explicitly.

```sh
fda-cli baseline update --config examples/quickstart/fda-cli.yaml --from out/first/results.json
```

The example writes `examples/quickstart/.fda-cli/baselines/sales.json`. The path is relative
to the configuration file and the filename is keyed by agent. Use separate directories or
explicit `--baseline` files for different environments, identities or subsets. The CLI
reads the reference on future runs. Updating it again replaces that copy.

### Interpret the decision

- The pass rate divides passing cases by cases with status `pass`, `fail` or `error`.
  Inspect `unclear`, `skipped` and `not_run` separately. An unstable case can still pass.
- Without a baseline, absolute rules such as a failed critical case still apply. A
  noncritical failure can appear in the report while the thresholds pass.
- With a comparable baseline, `gate.max_new_failures` limits regressions and
  `gate.max_drop_pp` limits the pass-rate drop in percentage points. The defaults are
  zero regressions and three points. Set `gate.fail_on_unstable_critical: true` to
  treat instability in critical cases as a threshold failure.
- Repeating a test with `policy: all` requires all attempts to pass. With `any`, one
  passing attempt suffices. With `majority`, more than half must pass.
- Changing the judge endpoint, model, protocol, effective generation settings or prompt
  invalidates relative thresholds. Rotating a key alone leaves the comparison intact.

Use `report` to revisit the stored decision without contacting Fabric. Older files without
a recorded decision show it as unavailable. JUnit describes individual case outcomes.

```sh
fda-cli report out/second/results.json --format md
fda-cli report out/second/results.json --format junit --out out/second/review.xml
```

## Use a judge

The judge is a separate model. Choose a server authorised to receive the question,
reference and agent answer. `llm_judge`, the refusal fallback, rubric scoring and factual scoring share
one connection. `calibrate` uses that connection without a Fabric login.

Set the two judge values in [your local settings](#point-the-cli-at-a-published-agent).
For the default `chat_completions` protocol, replace these example values with the
**full POST URL** and the model ID your server accepts.

```dotenv
FDA_CLI_JUDGE_ENDPOINT=https://llm.example.com/v1/chat/completions
FDA_CLI_JUDGE_MODEL=your-model-id
```

The [quickstart](../examples/quickstart/fda-cli.yaml) and [lab](../tests/live/fda-cli.yaml)
use the following settings.

```yaml
judge:
  endpoint: ${FDA_CLI_JUDGE_ENDPOINT}
  model: ${FDA_CLI_JUDGE_MODEL}
  protocol: chat_completions
  api_key_env: FDA_CLI_JUDGE_API_KEY
  temperature: 0
  json_mode: false
```

| Protocol | Example URL | Response text |
| --- | --- | --- |
| `chat_completions` (default) | `https://llm.example.com/v1/chat/completions` | `choices[0].message.content` |
| [`ollama`](https://docs.ollama.com/api/chat) | `http://127.0.0.1:11434/api/chat` | `message.content` |

For a local Ollama server, set `protocol: ollama`, supply its chat URL and the name
of a model available on that server. Both protocols use non-streaming requests.
Other APIs need a gateway exposing one of these formats. The CLI uses the URL as
given and never follows redirects. Omit query parameters, credentials and fragments.

If the server needs a bearer key, supply it via the environment variable named by
`api_key_env`. Use the literal variable name in YAML, without `${...}`. A missing or
empty variable sends no authorization header. Omit `api_key_env` or set it to `null`
to ignore a key in the shell when switching to an unauthenticated server. Use HTTPS
for remote endpoints. Fabric credentials stay with the agent.

Set `temperature: null` for models that reject a temperature parameter. Scored checks
request a JSON object in the prompt and validate it against a schema. Enable
`json_mode: true` to also send the protocol's JSON option if the server supports it.
The binary judge expects a one-word answer. An unrecognised verdict is `unclear`.

When migrating an earlier configuration, replace its judge block with the one above
and update the variables in `.env`. Historical reports remain readable. Review a new
baseline before using relative thresholds for the new judge.

See [analytical evaluation](analytical-evaluation.md) to review scoring rules, estimate
model requests and compare verdicts with human labels.

The full example includes a judge case. Remove `--tags kpi` to run it after configuration.
Use a full-suite reference for comparisons. You can also import existing ground truth.

```sh
fda-cli import examples/quickstart/ground_truth.csv --agent sales --out out/imported.yaml
fda-cli validate out/imported.yaml
```

Import creates one judge check per nonempty question. Replace checks for exact facts with
deterministic assertions where possible, then put the reviewed YAML in the agent's suites
directory. Keep all sensitive ground truth and run outputs in a location with appropriate
access controls.
