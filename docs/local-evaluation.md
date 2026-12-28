# Evaluate a Fabric Data Agent from your terminal

For a new project with the installed command, use
[`fda-cli init`](../README.md#start-a-project-from-the-installed-cli). You can validate
the generated files immediately. For your first evaluation, choose a published agent,
a known expected answer and either an Azure CLI session or
[a service principal](#use-a-service-principal).

The walkthrough below uses a [sample suite with fictional sales data](../examples/quickstart/).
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
PowerShell, then edit `.env`. In Bash, use `test -e .env || cp .env.example .env`.

```powershell
if (-not (Test-Path -LiteralPath .env)) {
    Copy-Item -LiteralPath .env.example -Destination .env
}
```

Remove the leading `# ` from the settings you use and enter the values after `=`.
Start with just the two Fabric IDs. The [live lab](../tests/live/fda-cli.yaml) and
the quickstart use the same names. Check the target when switching between them.

| Variable | Value | Used for |
| --- | --- | --- |
| `FDA_CLI_WORKSPACE_ID` | ID after `/workspaces/` | Fabric runs |
| `FDA_CLI_SALES_AGENT_ID` | ID after `/dataagents/` | Fabric runs |
| `FDA_CLI_JUDGE_ENDPOINT` | Full POST URL, including its path | Judge checks and calibration |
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

This repository ignores `.env`. In a new project, add `.env`, `out/` and
`.fda-cli/baselines/` to your own `.gitignore` before committing files.

For interactive use, run `az login` and select `auth.method: cli` to use that session.
The installed starter uses `cli`. The repository quickstart uses `default`, which
lets Azure Identity choose among available credentials.

## Use a service principal

For unattended runs, `auth.method: service_principal` authenticates as a Microsoft Entra
application. It requires no `az login` and never falls back to a signed-in user.

### Prepare Entra ID and Fabric

1. **Check the published agent.** Confirm the [MCP prerequisites](https://learn.microsoft.com/en-us/fabric/data-science/data-agent-mcp-server#prerequisites),
   including an active F2+ or Fabric-enabled P1+ capacity and the required tenant AI
   settings. Microsoft lists service principal access as a preview feature and
   [excludes agents connected to KQL databases](https://learn.microsoft.com/en-us/fabric/data-science/data-agent-service-principal#limitations).
2. **Register the application.** In the [Entra admin center](https://entra.microsoft.com/),
   open **Entra ID → App registrations**. Use an existing approved application or
   select **New registration** and register a single-tenant app in the Fabric tenant.
   Record the tenant and client IDs from **Overview**. Under **Certificates & secrets**,
   [add a credential](https://learn.microsoft.com/en-us/entra/identity-platform/how-to-add-credentials).
   Prefer a certificate for production. For a lab, a short-lived secret is sufficient.
3. **Check tenant access.** Ask a Fabric administrator to confirm that the application
   is covered by **Tenant settings → Developer settings → Service principals can call
   Fabric public APIs**. The Data Agent guide calls this **Service principals can use
   Fabric APIs**. If access is scoped to [security groups](https://learn.microsoft.com/en-us/fabric/admin/service-admin-portal-developer#service-principals-can-call-fabric-public-apis),
   include the service principal in an approved group.
4. **Grant workspace and source access.** In the agent's workspace, an Admin or Member
   can add the application by name under **Manage access**. Microsoft's
   [Data Agent instructions](https://learn.microsoft.com/en-us/fabric/data-science/data-agent-service-principal#step-3-grant-the-service-principal-access-to-the-workspace)
   specify Contributor or Member. Both [roles allow writes](https://learn.microsoft.com/en-us/fabric/fundamentals/roles-workspaces),
   so use a dedicated workspace for the lab. Confirm the application can read **every
   attached data source** and the rows needed for the expected answer.

### Configure the CLI

Replace the existing `auth` block in the project's `fda-cli.yaml`.

```yaml
auth:
  method: service_principal
```

Keep the [workspace and agent IDs](#point-the-cli-at-a-published-agent) from the MCP URL.
They select the target. Supply the following additional environment variables to the
CLI process through your secret manager. Keep secrets and private keys out of YAML,
shell history, logs and version control.

| Variable | What to supply |
| --- | --- |
| `AZURE_TENANT_ID` | Directory (tenant) ID from the app registration |
| `AZURE_CLIENT_ID` | Application (client) ID from the app registration |
| `AZURE_CLIENT_SECRET` | For secret authentication, the secret **Value** shown once on creation. The Secret ID will not work. |
| `AZURE_CLIENT_CERTIFICATE_PATH` | Path to a PEM or PKCS#12 file containing the certificate and its RSA private key. Register the public certificate in Entra. |
| `AZURE_CLIENT_CERTIFICATE_PASSWORD` | Password if the private key is encrypted |
| `AZURE_CLIENT_SEND_CERTIFICATE_CHAIN` | Set to `true` for [subject name and issuer authentication](https://learn.microsoft.com/en-us/python/api/azure-identity/azure.identity.certificatecredential). Defaults to `false`. |

Set both IDs and choose one credential. A nonempty `AZURE_CLIENT_SECRET` takes
precedence over the certificate. Unset it when testing a certificate, including
in the parent shell. Missing application credentials cause `run` to exit 3 before MCP.

### Verify the application

In a fresh [starter project](../README.md#start-a-project-from-the-installed-cli),
adapt the single case to a value the application can read. With the two Fabric IDs
in `.env` and the Entra credentials in the process environment, run from the project directory.

```sh
fda-cli validate
fda-cli run --env-file .env --agent sales --env local --out out/application
```

`validate` checks files offline. Only `run` tests access. Expect exit 0, one passing
attempt and zero judge calls. When switching identities, use a separate
[`baseline.path`](#compare-two-runs) for each. Changing `--out` only moves the reports
and results. The [RC2 lab](live-validation.md#service-principal-smoke-test-on-2026-12-27)
verified the client-secret path against a published agent.

For the same questions under multiple identities, use
[`identities run`](identity-comparison.md) to select credentials explicitly,
check source visibility and keep each profile's baseline separate.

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
| A refusal | `refusal: true` | English and Spanish patterns first, then a configured judge if needed |
| Response time | `max_latency_s: 60` | The measured response arrives within 60 seconds |

Both `validate` and `run` exit with code 2 before contacting Fabric if a `regex`
pattern fails to compile or a custom `llm_judge.prompt` omits any of the three
required placeholders `{query}`, `{expected_answer}` and `{actual_answer}`.

`numeric` accepts European and US number formats. By default any matching number can pass.
Use [scoped numeric checks](analytical-evaluation.md#bind-an-amount-to-its-context) when
the same answer includes several periods, markets or units. A scoped check requires the
requested labels and amount in one statement. `pick` is available only on unscoped checks.

The local refusal check recognises statements about missing information or access,
such as “I don't have permission” and “No tengo acceso”. An answer of zero orders
or a decrease in sales is an ordinary result. Only `refusal: true` with no matching
pattern can invoke a configured judge. Check the verdict's `details.by` field in
private JSON to distinguish `pattern` from `judge`.

The example's `reference_query` records how the expected value was obtained. The CLI
never executes that field. [Dynamic references](dynamic-references.md) require a
separate reviewed catalog. Offline `validate` identifies the suite file and case ID
for two warnings. A valid suite still exits 0.

- `query_contains` and `query_not_contains` require [generated queries](generated-queries.md)
  in the MCP result. Keep an independent check on the answer. Use
  `gate.fail_on_missing_query` to fail the run if a query check is skipped.
- A nonempty `turns` list starts a [conversation](conversations.md). Check the
  reported number of questions per attempt and the cost of all repetitions.

### Fabric CSV notices

Fabric can append a separate paragraph about a generated CSV to an otherwise correct
answer. A filename such as `sales_2025.csv` can add an extra number to a numeric check.
When every filename in the final notice matches an embedded CSV and an answer precedes it,
the CLI uses only that answer for assertions and judge prompts. If the attachment is
missing or the filename differs, the CLI keeps the full text.

Inspect `cases[].attempts[]` in the private `results.json` or the corresponding case
in `results.jsonl`. The `answer` field holds the evaluated text. When the CLI separates
a notice, `raw_answer` preserves the original text, including the filename. The CLI
does not copy the attached CSV or its metadata into these fields. Even with
`--details`, Markdown excerpts use `answer`. If an earlier run included a notice
in a failed check, review a fresh run before updating your baseline.

## Run a small suite

```sh
fda-cli run --env-file .env --config examples/quickstart/fda-cli.yaml --agent sales --env local --tags kpi --out out/first
```

This sends three questions to the published endpoint, with no judge required. An edit
to a local agent definition or a draft becomes testable over MCP only after you publish
the intended version using your usual process.

Use `--tags` and `--severity` together to narrow the selection. For example,
`--tags sales --severity critical` selects critical sales cases. The default concurrency is 2.

### Attempt budgets and recovery

Set `run.max_questions` to cover `repeat × (1 + number of prior turns)` for each
selected case. A conversation starts only if all its questions fit. The CLI
reserves attempts in suite order before running questions concurrently. Suppose
you select cases requiring three, three and one attempts and set the budget to five.
The first case gets three attempts, the second is `incomplete` with two attempts
and the last is `not_run`. The run exits 1 even if all five answers pass. Increasing
concurrency cannot make up the shortfall.

Inspect `metrics.planned`, `metrics.started` and `metrics.unstarted` in the private
results. The budget counts user questions. Network retries and judge requests
can add calls and cost. The CLI reuses a healthy MCP session for overlapping
requests and repetitions and discovers the tool once per session. A follow-up
includes earlier exchanges within its attempt. The CLI closes the session when the run ends.

When Fabric returns 401, the CLI requests a token again, opens a new session and
retries the operation once, even with `run.retries: 0`. Temporary failures such as
throttling, timeouts and dropped connections use `run.retries` with backoff and
honour `Retry-After`. On 429 the CLI keeps a healthy session while it waits.
A retry of an ordinary tool call can execute the question again. For a negotiated
[MCP task](performance-and-recovery.md#recover-an-interrupted-task) the CLI uses
the accepted task ID to resume retrieval within the same invocation.

The response time summary shows how many attempts have measurements, the slowest
case IDs and the p95 change against compatible baseline cases. Both
[latency limits](performance-and-recovery.md) are disabled by default.

### Diagnose a run

| Symptom | Next check |
| --- | --- |
| Exit 2 | Check YAML syntax, the baseline file and the selected environment. Uncomment required IDs in the file supplied to `--env-file`. |
| Repeated 401 or credential failure | Verify `auth.method` and the active identity. For CLI authentication, sign in with `az login`. |
| 403 or 404 | For 403 check the caller's access to the agent and data. For 404 check the workspace and agent IDs and publication. |
| Inactive capacity or no selected tables | Check workspace capacity and the published agent's table selection. |
| 429, timeout or transport error | Reduce `run.concurrency`, check connectivity and capacity, and review `run.timeout_s`. |
| Failed or unclear checks | Inspect the listed check types, `gate.reasons` and the individual attempts in `results.json` privately. |

Fatal service failures stop the run with exit 3. Queued work stops, and the CLI
closes the target after outstanding workers finish or cancel. A final report may
be missing. Inspect any records in `results.jsonl` before retrying. When every
case ends in a target error, the CLI writes `results.json` and exits 3. In a mixed
run, individual errors remain visible and the thresholds determine the exit code.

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
  Inspect `unclear`, `skipped`, `incomplete` and `not_run` separately. An unstable
  case can still pass. An incomplete case cannot pass or count as a fix under
  any policy. Its decisive attempts still contribute to the attempt pass rate.
- Without a baseline, absolute rules such as a failed critical case still apply. A
  noncritical failure can appear in the report while the thresholds pass.
- With a comparable baseline, `gate.max_new_failures` limits regressions and
  `gate.max_drop_pp` limits the pass-rate drop in percentage points. The defaults are
  zero regressions and three points. Set `gate.fail_on_unstable_critical: true` to
  treat instability in critical cases as a threshold failure.
- Repeating a test with `policy: all` requires all attempts to pass. With `any`, one
  passing attempt suffices. With `majority`, more than half must pass.
- Changing the judge endpoint, model, effective protocol, generation settings or prompt
  invalidates relative thresholds. Rotating a key alone leaves the comparison intact.

Use `report` to revisit the stored decision without contacting Fabric. Older files without
a recorded decision show it as unavailable. JUnit reports `unclear`, `skipped`,
`incomplete` and `not_run` as skipped. For an incomplete case the skip message
includes the attempt count. Use the original run exit code for the overall decision.

```sh
fda-cli report out/second/results.json --format md
fda-cli report out/second/results.json --format junit --out out/second/review.xml
```

## Use a judge

The judge is a separate model. Choose a server authorised to receive the question,
reference and agent answer. `llm_judge`, the refusal fallback, rubric scoring and factual scoring share
one connection. `calibrate` uses that connection without a Fabric login.

Set the **full POST URL** and the model ID your server accepts in
[your local settings](#point-the-cli-at-a-published-agent). For example, a Responses
server might use the following values.

```dotenv
FDA_CLI_JUDGE_ENDPOINT=https://llm.example.com/v1/responses
FDA_CLI_JUDGE_MODEL=your-model-id
```

The [quickstart](../examples/quickstart/fda-cli.yaml) and [lab](../tests/live/fda-cli.yaml)
use the following settings.

```yaml
judge:
  endpoint: ${FDA_CLI_JUDGE_ENDPOINT}
  model: ${FDA_CLI_JUDGE_MODEL}
  protocol: auto
  api_key_env: FDA_CLI_JUDGE_API_KEY
  # temperature: null
  json_mode: false
```

With `protocol: auto` or no protocol setting, the CLI recognises paths ending in
`/responses` or `/api/chat` and uses `chat_completions` for all other paths.
Detection ignores trailing slashes. If a gateway uses a different path, set the
protocol explicitly. The CLI sends requests only to the supplied URL, leaves the
path intact and never follows redirects. Omit query parameters, credentials and fragments.

| Protocol | Example URL | Text read by the CLI |
| --- | --- | --- |
| `responses` | `https://llm.example.com/v1/responses` | Assistant `output_text` parts in `output` |
| `chat_completions` | `https://llm.example.com/v1/chat/completions` | `choices[0].message.content` |
| [`ollama`](https://docs.ollama.com/api/chat) | `http://127.0.0.1:11434/api/chat` | `message.content` |

All requests are non-streaming. Responses requests use `input` and set `store: false`.
The CLI ignores reasoning items. An incomplete or refused judge reply, or one
without usable assistant text, yields `unclear`.

If the server needs a bearer key, supply it via the environment variable named by
`api_key_env`. Use the literal variable name in YAML, without `${...}`. A missing or
empty variable sends no authorization header. Omit `api_key_env` or set it to `null`
to ignore a key in the shell when switching to an unauthenticated server. Use HTTPS
for remote endpoints. Fabric credentials stay with the agent.

By default, the CLI omits `temperature` for Responses and sends zero for Chat
Completions and Ollama. Set `temperature: null` to omit the parameter for any
protocol, or set a number supported by your model.

Scored checks request a JSON object in the prompt and validate it against a schema.
If the server supports JSON mode, `json_mode: true` also enables `text.format` for
Responses, `response_format` for Chat Completions or `format` for Ollama. The
binary judge still expects a one-word answer. An unrecognised verdict is `unclear`.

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
