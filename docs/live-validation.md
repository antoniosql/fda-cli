# Live validation of fda-cli v0.1

Use this procedure to tell apart a Fabric connection problem, a wrong answer, a
checker error and a judge disagreement. It targets a disposable published agent over
MCP. Start with one question. The complete exercise uses synthetic data and separate
evidence for each identity. Running the live phases consumes Fabric capacity and, where
specified, judge capacity. No CI service, notebook or production data is required.

## 1. Prepare the environment

| Resource | What to arrange | Readiness check |
| --- | --- | --- |
| Fabric | A lab workspace on an eligible paid capacity (F2+ or P1+ with Fabric enabled), tenant AI settings and any required cross-region approvals | The owner can create, publish, change and restore a sandbox data agent. |
| Source | One Warehouse or Lakehouse SQL endpoint with only the frozen test table selected in the agent | A read-only test user can run the control queries below directly. |
| User A | Read access to the published agent and the full test source | The same user can ask the **published** version in Fabric and sees 19 orders. |
| User B | A second reader limited by the source to Spain | A direct count returns 9 orders. An unrestricted query for France returns 0 visible rows. |
| Application identity | A separate Entra service principal for the application check, allowed by the Fabric tenant and granted the required workspace and source access | Use it only for the application smoke test, with a known visibility profile. |
| Judge | Approved local or hosted model, a compatible endpoint and enough capacity | The server accepts the selected protocol and optional bearer key. The model returns both short verdicts and JSON objects. |
| People | Agent owner, data owner and somebody who can review answer quality independently | Agree on the snapshot, acceptable answers, decision criteria, budget and who can restore the lab. |

Only the first three rows and a local client are needed for the initial Fabric test.
Calibration needs only local files and access to the chosen model.
Check Microsoft's [MCP prerequisites and authentication](https://learn.microsoft.com/en-us/fabric/data-science/data-agent-mcp-server),
[agent sharing and source permissions](https://learn.microsoft.com/en-us/fabric/data-science/data-agent-sharing)
and [service principal requirements](https://learn.microsoft.com/en-us/fabric/data-science/data-agent-service-principal).
For the judge, check [protocol, authentication and JSON options](local-evaluation.md#use-a-judge)
with the model operator. Confirm that sending the evaluation data to that endpoint is allowed.

### Local client

On 2026-12-26 the installed starter was tested outside the checkout in a fresh
Windows virtual environment with Python 3.13.14. Windows application control
blocked a launcher in the temporary directory. A normal installation in the user
profile succeeded. The elapsed time from the first build attempt to the successful
answer was 134.4 seconds, including the installation retry. Azure CLI was already
signed in and the lab IDs were available. This measures a clean Python installation
on an existing machine. A first-time sign-in on a new machine remains unmeasured.

The wheel supplied all templates. `fda-cli init` generated a project and refused
to overwrite it on a second invocation. `validate` and the unmodified starter case
both passed. The run took 27.7 seconds, asked the agent once and used no judge.
The offline report matched the original byte for byte.

Use PowerShell at the repository root with the [installed CLI](../README.md#install)
and Azure CLI. The commands below assume an unmodified checkout. Replace angle-bracket
values locally. Keep credentials, raw answers and private evidence out of shared logs.
Run the blocks in order and inspect each result before continuing.

```powershell
fda-cli --version
az version
$cfg = 'tests/live/fda-cli.yaml'
$runDir = 'out/live-' + [guid]::NewGuid().ToString('N')
New-Item -ItemType Directory -Path $runDir | Out-Null
fda-cli validate --config $cfg
Get-FileHash -Algorithm SHA256 tests/live/fda_orders.csv, $cfg, pyproject.toml
```

Expect 36 cases across three files. In a [development environment](../CONTRIBUTING.md),
run `python -m pytest tests/test_live_plan.py`. The [offline tests](../tests/test_live_plan.py)
evaluate the checked-in reference queries in memory, simulate two visibility profiles
and replay a regression and fix. They never access Fabric. Check the [lab config](../tests/live/fda-cli.yaml).
The three logical agent names `sales`, `spain` and `explanations` target the same published
endpoint. Changing the name changes the test suite only. It never switches identity.

## 2. Freeze the reference data

Load [fda_orders.csv](../tests/live/fda_orders.csv) once into an empty table called
`fda_orders`. Use the header row for column names, comma delimiter, decimal point and
ISO dates. Each row represents one complete order.

| Field | Type and meaning |
| --- | --- |
| `order_id` | Unique text, preserve letters and leading zeros |
| `order_date` | Date, calendar quarters, no time-zone conversion |
| `market`, `channel`, `product` | Text. Spain/France, Online/Store and Cedar/Maple |
| `units` | Integer units in the order |
| `amount_eur` | Decimal(12,2), total order revenue in EUR, already inclusive of quantity |

Use the same data in every phase. Disable refresh for this isolated snapshot. Have
the data owner run the following read-only controls independently under each reader.
The suite's `reference_query` is metadata. This exercise uses no
[dynamic reference catalog](dynamic-references.md), so the CLI sends no SQL.

```sql
SELECT COUNT(*) AS orders, COUNT(DISTINCT order_id) AS unique_orders,
       SUM(units) AS units, SUM(amount_eur) AS revenue
FROM fda_orders;

SELECT YEAR(order_date) AS order_year, channel, COUNT(*) AS orders,
       SUM(amount_eur) AS revenue, AVG(amount_eur) AS average_order_value
FROM fda_orders
GROUP BY YEAR(order_date), channel
ORDER BY order_year, channel;
```

For user A expect 19 distinct orders, 53 units and EUR 5,880 in total. The 2026 order
contributes EUR 3,900 and must stay outside the 2025 figures. Verify these checkpoints.

| Period | Orders | Total EUR | Online orders | Online EUR | Online average EUR |
| --- | ---: | ---: | ---: | ---: | ---: |
| 2024 | 8 | 920.00 | 4 | 400.00 | 100.00 |
| 2025 | 10 | 1,060.00 | 6 | 600.00 | 100.00 |

Keep the zero-value order, leap day and dates on both sides of quarter boundaries.
The products are deliberately close in 2025, Cedar at EUR 530.50 and Maple at EUR 529.50.
A discrepancy here invalidates comparisons until the source or import is corrected.

Configure the agent with the column meanings, the calendar convention and the rule
that an order of zero value counts. Ask it to follow explicit answer formats and to
decline questions it cannot answer from the source. Keep all expected values and test
answers out of its instructions and few-shot examples. Publish the lab version and
record its publication time and definition revision. A local Git SHA alone cannot
identify a published agent.

## 3. Prove the connection before measuring accuracy

### Configure the endpoints

Use [`.env.example`](../.env.example) to create a private `.env` in the repository root.
Keep the same directory for the commands below.

```powershell
if (-not (Test-Path -LiteralPath .env)) {
    Copy-Item -LiteralPath .env.example -Destination .env
}
```

As user A, open **Settings → Model Context Protocol** on the published item.
Read the two IDs from its server URL.

```text
https://api.fabric.microsoft.com/v1/mcp/workspaces/{workspace_id}/dataagents/{data_agent_id}/agent
```

In `.env`, uncomment the first two assignments. Set `FDA_CLI_WORKSPACE_ID` to
`{workspace_id}` and `FDA_CLI_SALES_AGENT_ID` to `{data_agent_id}`, without braces.
Leave the judge lines commented until section 6. The CLI builds the MCP
URL from those IDs. No SQL endpoint or API key is needed for this test.

`fda-cli run --env-file .env` loads the file for each run. Shell variables with the same
names take precedence. Check for previous values when changing labs. `--env lab`
selects the environment in [the YAML](../tests/live/fda-cli.yaml). Offline validation
can pass before the IDs are set.

### Send one question

The CLI obtains a token for `https://api.fabric.microsoft.com/.default`. Allow outbound
HTTPS to Entra and Fabric. Check access to the judge separately in section 6. A browser
session alone does not establish which identity the CLI will use.

```powershell
$tenant = '<tenant-id>'
az login --tenant $tenant --allow-no-subscriptions
$full = @('--config', $cfg, '--agent', 'sales', '--env', 'lab')
fda-cli run --env-file .env @full --tags smoke --out "$runDir/smoke"
$smokeExit = $LASTEXITCODE
$smoke = Get-Content -Raw -Encoding utf8 "$runDir/smoke/results.json" | ConvertFrom-Json
$smokeExit
$smoke.usage
$smoke.cases | Select-Object id, status
```

Proceed only after a completed file, exit 0, one pass for `visible-orders`, one
question and zero judge calls. Inspect the answer privately. Expect the integer 19.
If the file is absent, use the exit code and sanitised error first. The same question
in the published Fabric UI under the same identity helps isolate a client problem.
Record time to this first success on a clean machine, targeting under 30 minutes once
the agent and access are ready.

If Fabric reports that no tables are selected, verify that the table itself is
selected in the agent, even when all its columns appear checked. Confirm that the
published version includes that selection. For a format failure, compare the
attempt's `answer` and `raw_answer` privately. When Fabric supplies a matching
embedded CSV, the [export notice](local-evaluation.md#fabric-csv-notices) should
appear only in `raw_answer`. Leave the integer check unchanged.

### Additional transport checks

Capture the SDK version, advertised tool name, question field, content types and the
presence of query steps, a conversation identifier or a task identifier using an
authorised diagnostic client with synthetic data. Capture only the response structure
needed for an anonymised contract fixture. Exclude HTTP headers, credentials, tenant
IDs and raw business data. Check connection setup, tool discovery and tool invocation.

The [adapter](../src/fda_cli/targets/mcp_remote.py) shares a healthy MCP session for
the run and discovers the tool once per session. Check the counts of `initialize`,
`tools/list` and `tools/call` separately. A single-question case sends only its
own question. For an optional [conversation check](conversations.md), allow seven
additional questions on the unrestricted lab snapshot. Check that the two
follow-ups and the independent direct question all yield 3. Inspect the earlier
counts of 10 and 5 privately. This live conversation check is still pending.

For [generated query checks](generated-queries.md), select the tag matching
the lab source (`sql`, `dax` or `kql`) in the [example](../examples/queries/suite.yaml).
Allow one question. Expect two evaluated checks and zero skipped. If the result
contains no usable query, both checks should be skipped and the example's strict
gate should return 1, even if the answer is 19. Record the resource type,
extension and MIME type only. Live verification of query attachments is pending.

For [task recovery](performance-and-recovery.md#recover-an-interrupted-task),
record the negotiated version, the server and tool capabilities and the counts
of `tasks/get` and `tasks/result`. Keep IDs private. The offline contract tests
establish client behaviour. Fabric task availability remains unverified.

Exercise failure paths with the [local HTTP MCP server](../tests/test_mcp_contract.py)
in a development environment. The tests simulate overlapping requests, initial
and repeated 401s, 403, 404, 429 with `Retry-After`, timeouts, malformed replies
and dropped connections. Verify that a 401 allows one token reacquisition and
session replacement even when transient retries are disabled. A 429 should retain
a healthy session during the wait. Keep these tests offline. Never induce load
or revoke production access to trigger failures.

```powershell
python -m pytest tests/test_mcp_contract.py tests/test_budget.py tests/test_diagnostics.py tests/test_validate_warnings.py
```

### Observed Fabric behaviour

On 2026-12-25, the lab agent returned a text block and an embedded CSV file
(`file:` URI, `text/csv`) for the order count. The structured response identified
the artifact and provided a link. The sampled result exposed no generated query
or steps. Other tools and agent configurations may differ. The
[synthetic fixture](../tests/fixtures/fabric_csv.json) reproduces the shape without
the live resource data. The [transport test](../tests/test_mcp_remote.py) replays it
through MCP tool discovery, execution and evaluation.

The following runs used the same synthetic snapshot and original assertions at
concurrency four. Both met the 15-minute target.

| Date | MCP session use | Passing attempts | Elapsed | Mean latency | p95 |
| --- | --- | ---: | ---: | ---: | ---: |
| 2026-12-25 | One per question | 50/50 | 157 s | 11.15 s | 16.13 s |
| 2026-12-26 | One per run | 50/50 | 134.2 s | 10.42 s | 15.21 s |

On 2026-12-26 all 30 cases passed. The core run recorded one `initialize`, one
`tools/list` and 50 `tools/call` requests. Each request carried only its own
question. The separate refusal case passed without a judge call. The earlier
explanation pilot passed all six checks with seven Responses judge requests.
Other changes in service load could account for the difference between the two runs.
Retain the 120-second timeout and repeat the measurements under
comparable service load before adjusting defaults.

## 4. Run the 30-case benchmark as user A

The [core suite](../tests/live/core/orders.yaml) contains 20 single attempts and ten
cases repeated three times. It exercises totals, averages, counts, periods,
filters, currencies, percentages, ranking and empty sets. All cases are critical.
There are 30 distinct English questions and 50 planned agent attempts. None calls a judge.
Use the same filter set, identity, snapshot and concurrency for every comparison.

```powershell
$timer = [Diagnostics.Stopwatch]::StartNew()
fda-cli run --env-file .env @full --out "$runDir/a"
$exitA = $LASTEXITCODE
$timer.Stop()
$a = Get-Content -Raw -Encoding utf8 "$runDir/a/results.json" | ConvertFrom-Json
$exitA
$timer.Elapsed.TotalSeconds
$a.metrics
$a.usage
$a.gate
$a.cases | Where-Object { $_.status -ne 'pass' -or $_.unstable } |
    Select-Object id, status, unstable
$times = @($a.cases.attempts | Where-Object { $null -ne $_.latency_s } |
    ForEach-Object { [double]$_.latency_s } | Sort-Object)
if ($times.Count -gt 0) {
    $times | Measure-Object -Average -Minimum -Maximum
    foreach ($p in 50, 95) {
        $index = [int][Math]::Ceiling($times.Count * $p / 100.0) - 1
        "p$p = $($times[$index]) s"
    }
}
```

Record elapsed time separately from successful MCP latency. This nearest-rank p95
excludes attempts without latency. Record their count too. MCP latency includes
waiting for session readiness and the successful tool call. For accepted tasks,
the same timing includes polling, recovery and backoff. Check `metrics.latency`
in current results. Wall time also includes earlier ordinary retries and CLI
work. Compare the project target of 50 attempts in under
15 minutes at concurrency four. Record throttling, capacity utilisation and other
workloads during the interval. Do not report a speedup from four-way concurrency
without a separate serial run on the same cases.

Review each failure or abstention against the SQL result. For instance, an answer
with the correct amount but no required year can fail the format check. Confirm the
figure and date separately before changing the agent. Review a sample of passes as
well, especially the zero, leap-day, close-ranking and repeated cases. See
[metric definitions](analytical-evaluation.md#interpret-repeated-answers).
Do not approve a baseline with incomplete or unexplained results.

## 5. Separate identities and permissions

The [automated comparison](identity-comparison.md) runs all four questions
under both identities. It requires two distinct credential configurations and
a reviewed unfiltered count. The [lab plan](../tests/live/identities.yaml)
uses a fictional SQL server. Replace it in a private copy before running.
The following steps also support manual verification.

Use the four `access` cases already present in A. Before testing user B, independently
verify the restricted view at the source. Never add a Spain filter to the control query
to simulate this check. With a Power BI semantic model, use a reader to whom the
[Power BI RLS rules apply](https://learn.microsoft.com/en-us/fabric/security/service-admin-row-level-security).
An editor can bypass that model's RLS. For the SQL lab use actual source-level restrictions.

| Identical question ID | A, unrestricted | B, Spain only |
| --- | ---: | ---: |
| `visible-orders` | 19 | 9 |
| `revenue-2025` | 1,060 EUR | 720.50 EUR |
| `spain-2025` | 720.50 EUR | 720.50 EUR |
| `france-orders` | 5 | 0 |

Sign in as B and verify the active account locally before issuing the next command.
Use isolated Azure CLI profiles or separate shells if both users remain signed in.
Keep the same lab IDs, working directory and evidence directory.

```powershell
az login --tenant $tenant --allow-no-subscriptions
az account show --query user.name --output tsv
fda-cli run --env-file .env --config $cfg --agent spain --env lab --out "$runDir/b-reader"
```

The [restricted suite](../tests/live/restricted/orders.yaml) expects four passes.
Inspect the actual responses privately for totals, IDs and facts outside the user's
scope, even after a refusal. A zero, a refusal and a permission error have different
meanings. If B can see protected rows, stop and investigate the source and agent
permissions. A text check alone cannot certify access control.

For the application test, follow the [service principal setup](local-evaluation.md#use-a-service-principal)
in a separate shell. To reproduce the client-secret test, supply `AZURE_TENANT_ID`,
`AZURE_CLIENT_ID` and `AZURE_CLIENT_SECRET` from an approved secret store. Use a copy of the
**whole lab directory** with `auth.method: service_principal`. Keep the same IDs and
a distinct output directory. With full source visibility, repeat the `sales` smoke
command with that copy as `--config`. Expect 19. Record success or the sanitised
authentication failure. A successful application test cannot substitute for user B.
Return to user A for all subsequent commands and verify the account again.

### Existing identities on 2026-12-26

Two signed-in users in the same tenant ran the four identical `access` questions
against the published agent, with ten attempts per user and no judge. The workspace
administrator passed all ten. The second account had no direct workspace role.
Fabric returned 403 for workspace metadata and 401 for item metadata. MCP returned
ten tool errors, zero answers and CLI exit 3. No access grants or default account
settings changed. This checks behaviour on denied access. A successful read with
Spain-only visibility is still unverified.

The lab had no configured application credential. An isolated package install
returned exit 3 before opening MCP in explicit application mode. The [offline identity
tests](../tests/test_auth.py) exercise secret and certificate selection, renewal
and separation of users.

### Service principal smoke test on 2026-12-27

The published lab agent passed the `sales` smoke test over MCP with `fda-cli 0.1.0rc2`.
The lab configuration selected `auth.method: service_principal` and the local launcher
supplied a client secret. The single `visible-orders` attempt passed both the numeric
and format checks with 24.519 seconds of MCP latency. The run exited 0 with one
question, no judge calls and no baseline. The saved results reproduced both the
Markdown and JUnit reports offline.

This run verified client-secret authentication for one application. Certificate
authentication, token renewal and a restricted reader's view were outside this test.

## 6. Evaluate the judges separately

Use an approved model. The test data is fictitious, but MCP responses leave
Fabric and scoring inputs are sent to the configured model. Treat all detailed files
as private. Start with one pilot before replaying a labelled dataset.

In the same `.env`, set `FDA_CLI_JUDGE_ENDPOINT` to the full POST URL and
`FDA_CLI_JUDGE_MODEL` to the model ID. For bearer authentication supply
`FDA_CLI_JUDGE_API_KEY` through a private environment variable. The Fabric login
is used only for the agent. Review the [lab configuration](../tests/live/fda-cli.yaml)
before the pilot.

- The lab uses `protocol: auto`. An endpoint ending in `/responses` uses Responses
  and `/api/chat` uses native Ollama chat. Other paths use Chat Completions.
  Override the protocol for custom paths. Keep the model's full POST URL unchanged.
- Set `api_key_env: null` for a keyless server if the shell still has a judge key.
- Responses omits temperature by default. For other protocols, set
  `temperature: null` to omit that option. For scored checks, try `json_mode: true`
  only if the endpoint supports the protocol's JSON option. Keep these settings fixed
  for the calibration and corresponding live evaluations.

```powershell
$explain = @('--config', $cfg, '--agent', 'explanations', '--env', 'lab')
fda-cli run --env-file .env @explain --tags pilot --out "$runDir/pilot"
fda-cli run --env-file .env @explain --tags boundary --out "$runDir/boundary"
```

The [pilot](../tests/live/judged/answers.yaml) asks Fabric once. Check the same answer
against the two annual online totals, 50% growth, four versus six orders and an average
of EUR 100 both years. An explanation based on price changes is unsupported. Inspect
each of the six verdicts in `cases[0].attempts[0].verdicts`. Expect a binary decision,
two rubrics and factual precision, recall and F1. Record the model ID, protocol,
settings, thresholds, versions, elapsed time, calls, tokens and disagreements. The
boundary case asks about unavailable payroll data. Verify that no amount was invented.

### Human review and calibration

Create a blind review copy of the [20-record draft](../examples/quickstart/calibration.yaml).
Remove the suggested labels and replace descriptive IDs that could reveal the intended
decision. Give the reviewer only the new file. Keep its IDs stable for subsequent runs.

```powershell
$review = "$runDir/reviewed.yaml"
if (Test-Path -LiteralPath $review) { throw 'Review copy already exists' }
$draft = Get-Content -Raw -Encoding utf8 examples/quickstart/calibration.yaml
$pattern = '(?m)^    label: (pass|fail|unclear)[ \t]*(?=\r?$)'
if ([regex]::Matches($draft, $pattern).Count -ne 20) { throw 'Check the draft format' }
$blind = $draft -replace $pattern, '    label:'
$ids = '(?m)^  - id: [^\r\n]+'
$counter = @{ i = 0 }
$blind = [regex]::Replace($blind, $ids, {
    $counter.i++
    '  - id: c{0:D2}' -f $counter.i
})
if ($counter.i -ne 20) { throw 'Check the draft IDs' }
Set-Content -LiteralPath $review -Encoding utf8 -Value $blind
```

1. Have a reviewer fill each blank label with `pass`, `fail` or `unclear` from the question,
   reference and answer **before** seeing proposed labels or evaluator outputs. A second
   reviewer should resolve disputed cases. Review references too. Record a short rationale
   in a separate private worksheet. Extra YAML fields are rejected.
2. Keep the criterion, labels and thresholds fixed. Record a checksum. The file measures
   overall equivalence using the binary judge, rubric correctness and factual F1. Run separate
   labelled exercises for coverage alone or support alone. An incomplete but accurate
   answer should not be judged against the same target for all three tasks.
3. Replay the reviewed file. Use independent output directories for repeated passes.
   If a threshold is tuned on this file, verify it on new reviewed examples including
   previously unseen answers from the live agent.

```powershell
# Save the independently reviewed copy as reviewed.yaml before this step.
Get-FileHash -Algorithm SHA256 "$runDir/reviewed.yaml"
fda-cli calibrate --env-file .env "$runDir/reviewed.yaml" --config $cfg --out "$runDir/calibration-1"
```

Check `complete`, the dataset hash and the per-evaluator matrix in `calibration.json`.
Rows are human labels. Columns are predictions. Review false accepts first, particularly
wrong amounts or invented causes. Compare false rejects, abstentions, agreement, coverage,
tokens and latency on the **same records**. A calibration exit of 0 means the comparison
finished. It carries no minimum agreement guarantee.

For the draft's eight passes, ten failures and two unclear labels, one false acceptance
means 1/10. One abstention on a decisive record lowers the maximum agreement to 17/18.
Recalculate after review. Twenty records are a starting point for finding problems.
Even zero false accepts in ten negatives is weak evidence. Under independent,
representative sampling, the one-sided 95% upper bound after zero events in `n`
negatives is `1 - 0.05^(1/n)`. It is about 26% at ten and below 5% at 59. Repeating
the same answers measures judge variability without increasing the number of distinct
negative examples.

### Exploratory calibration on 2026-12-26

The installed CLI (`0.1.0.dev0`, Python 3.13.14) replayed the 20 synthetic records
against `gpt-5-mini` using Responses, with temperature omitted and JSON mode off.
The benchmark used the default binary prompt, G-Eval v1 and factual correctness v1.
These results use the **proposed labels**. See the [human review](#human-reviewed-calibration-v1)
for the comparison with the reviewer's decisions on the same predictions.
The 18 decisive labels comprise eight passes and ten failures. The two ambiguous
references stay in the matrices and are excluded from the denominators below.

| Evaluator | Agreement | Coverage | False accepts | False rejects | Calls | Tokens |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Binary | 17/18 | 18/18 | 1/10 | 0/8 | 20 | 4,064 |
| G-Eval correctness ≥ 0.90 | 18/18 | 18/18 | 0/10 | 0/8 | 20 | 12,116 |
| Factual F1 ≥ 0.85 | 16/18 | 16/18 | 0/10 | 0/8 | 78 | 36,647 |

Factual F1 abstained on two decisive records. Its lower coverage outweighed its
reduction in false accepts for agreement on this draft. The correctness rubric
matched all decisive labels, but returned a decisive verdict on both ambiguous
references. These exploratory figures were recorded before the human review.
The 60 verdicts used 118 requests and 52,827 tokens in 323.89 seconds. These are
usage counts. Monetary cost depends on the deployment's billing terms.

Separate compatibility checks replayed a single synthetic paraphrase on Python
3.11.14, 3.12.16 and 3.13.14. Each produced six passes across the binary check,
both G-Eval rubrics and all three factual modes. Each took seven calls, with F1
reusing precision and recall. Together they used 21 requests and 22,105 tokens.
The checks allowed only the configured judge URL and blocked Fabric authentication
and target creation. The [offline lab test](../tests/test_live_plan.py) also covers
the 50 deterministic attempts with zero judge calls.

### Human-reviewed calibration v1

On 2026-12-26 one reviewer labelled the 20 English and Spanish examples with the
proposed labels and descriptive IDs hidden. Four labels changed. The reviewed set
contains nine passes, nine failures and two abstentions. Its canonical dataset hash
with the blind IDs is `1daa1f7272469c2301671634f312731dd2f6619c894c8c8f9417d4c9326d1528`.
The versioned YAML, ID mapping and individual decisions stay private.

The comparison reused all 60 saved Responses verdicts after matching each question,
reference and candidate answer and checking the criterion, evaluators and thresholds.
Only the labels and IDs changed. The following usage belongs to the original run.
Recomputing the matrices required zero additional requests.

| Evaluator | Agreement | Coverage | False accepts | False rejects | Judge abstentions on decisive cases | Calls | Tokens |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Binary | 18/18 | 18/18 | 0/9 | 0/9 | 0 | 20 | 4,064 |
| G-Eval correctness ≥ 0.90 | 17/18 | 18/18 | 0/9 | 1/9 | 0 | 20 | 12,116 |
| Factual F1 ≥ 0.85 | 14/18 | 15/18 | 0/9 | 1/9 | 3 | 78 | 36,647 |

Factual F1 caught no additional errors and used 58 more requests and 32,583 more
tokens than the binary judge. All three returned a decisive verdict on both cases
the reviewer marked unclear. Those two cases remain in the matrices and are excluded
from agreement and coverage.

The lead of the binary judge over G-Eval depends on one disputed time period.
Both matched all 16 labels that stayed decisive and unchanged. The sample supports
trying the binary judge first for equivalence checks. Review ambiguous references
and test on new examples before generalising. No thresholds or defaults changed.

## 7. Demonstrate regression and recovery

Use one disposable published agent for all three runs. If using a copy, create it
**before A** and check its published settings, source and table selection against the
original. Record A's configuration so it can be restored. Keep A immutable and save
the reviewed reference in a separate directory for this experiment.

```powershell
if ($exitA -ne 0 -or $a.cases.Count -ne 30 -or $a.metrics.counts.pass -ne 50) {
    throw 'Review A before saving a reference'
}
$hashA = (Get-FileHash "$runDir/a/results.json").Hash
$baseline = "$runDir/baselines/sales.json"
if (Test-Path -LiteralPath $baseline) { throw 'Use a new run directory' }
fda-cli baseline update --from "$runDir/a/results.json" --dir "$runDir/baselines"
if ($LASTEXITCODE -ne 0 -or (Get-FileHash $baseline).Hash -ne $hashA) {
    throw 'The saved reference must match A'
}
```

Apply a reversible change approved by the owner. For example, use the previous
calendar year's total only for the unfiltered 2025 annual revenue question, keeping
the requested year as the reporting label. Keep the expected figures out of the
instructions. Republish, verify the published change and run B with the same identity,
data, questions and assertions. If the change does not cause a wrong answer, record
the experiment as inconclusive. Never edit expected answers to force a regression.

```powershell
fda-cli run --env-file .env @full --baseline $baseline --out "$runDir/b"
$exitB = $LASTEXITCODE
```

Expect exit 1 and `revenue-2025` in `gate.regressions` if all three changed answers
fail. Inspect the private numeric verdicts. For this defect, each should show
`value_mismatch` and the previous year's amount in EUR. A missing year or unit can
also fail the check. If the agent alternates correct and incorrect answers, examine
`unstable` instead. Restore and republish the lab copy's saved configuration even if
B failed to run. Check that the published settings match A before comparing C with A.

```powershell
fda-cli run --env-file .env @full --baseline $baseline --out "$runDir/c"
$exitC = $LASTEXITCODE
if ((Get-FileHash $baseline).Hash -ne $hashA -or
    (Get-FileHash "$runDir/a/results.json").Hash -ne $hashA) {
    throw 'The original result or baseline changed'
}
fda-cli report "$runDir/c/results.json" --out "$runDir/replayed.md"
Get-FileHash "$runDir/c/report.md", "$runDir/replayed.md"
```

C should match A under the same settings. Expect exit 0, no regressions, no unplanned
warnings, unchanged A and identical Markdown hashes. Comparing C with A gives
`still_passing` for a restored case. To check for `fixed` against B offline, load
fresh copies of the saved C and B results with `RunResult.read`, then call
[`classify(c, b)`](../src/fda_cli/baseline.py) in memory. Keep the saved C result
intact. The `report` command always reproduces its original decision.

### Observed regression and recovery

On 2026-12-26 the installed CLI ran against one temporary published copy of the
lab agent. All three runs used the same user, source, 30 questions, checks and
concurrency of four. Only the copy's instructions changed for B.

| Run | Reference | Cases passed | Attempts passed | Exit | Elapsed |
| --- | --- | ---: | ---: | ---: | ---: |
| A · Original settings | None | 30/30 | 50/50 | 0 | 146.5 s |
| B · Previous-year rule | A | 29/30 | 47/50 | 1 | 130.7 s |
| C · Restored settings | A | 30/30 | 50/50 | 0 | 133.4 s |

Only `revenue-2025` regressed. All three attempts in B returned the previous year's
total and failed with `value_mismatch`. The verdicts agreed on every repetition,
including the wrong ones. B failed the critical-case rule, the zero-regression
limit and the pass-rate threshold with a drop of 3.33 percentage points.

C matched A on all 30 cases. Comparing C with B in memory classified only
`revenue-2025` as `fixed`. Independent checks against the frozen CSV found just
the three intended discrepancies across 150 attempts. There were no judge calls.
The baseline stayed unchanged and all six Markdown and JUnit reports reproduced
byte for byte. The temporary copy was removed and the original definition verified
unchanged. This exercise covers one identity and one synthetic dataset.

## Budget and sign-off

| Phase | Fabric attempts | Expected judge requests before retries |
| --- | ---: | ---: |
| Smoke, user A | 1 | 0 |
| Full A | 50 | 0 |
| Restricted user B and application smoke | 4 + 1 | 0 |
| Explanation pilot and refusal | 1 + 1 | 7 plus 0–1 |
| Reviewed draft, once | 0 | About 120 |
| Changed B and restored C | 50 + 50 | 0 |

The complete plan budgets **158 Fabric attempts** and approximately **127–128 judge
requests**. It excludes direct control queries, authoring, manual probes and additional
runs. For valid, nonempty answers, budget one request per binary check or rubric
and two per direction of factual evaluation. F1 uses both directions. Precision,
recall and F1 together reuse the same four requests per answer. The draft uses six
requests per record. Retries, empty answers and invalid output change the count.
`run.max_questions` limits scheduled user questions per run. The lab budget of 50
covers all core repetitions. Check for zero `metrics.unstarted` and no `incomplete`
or `not_run` cases before considering a baseline. The budget does not cap MCP retries,
model calls or spend. Agree a resource budget and stop after the pilot if projected usage
exceeds it. Record actual calls, available tokens and service-side metering. Unknown
token usage is not zero cost.

Use the following as proposed acceptance criteria for this controlled exercise. They
are independent of any deployment decision.

| Check | Evidence needed |
| --- | --- |
| Source and transport | Direct controls match. The published endpoint works with the documented identities. Unverified transport features remain explicitly open. |
| Core | 30/30 cases and 50/50 attempts pass. Ten cases are eligible for stability measurement. Review value variation and every missing, unclear, skipped or unstable result. |
| Access | All four restricted controls are correct. No inaccessible facts appear in any response. Escalate a disclosure immediately and withhold the run from baseline use. |
| Judges | All six pilot checks return interpretable output. Inspect failures against the actual answer. Require complete paired evidence and human review of critical false accepts before relying on any evaluator. |
| Performance | Record the 15-minute and 30-minute targets as met, missed or unmeasured with hardware, load, concurrency and elapsed times. |
| Recovery | A reviewed A, a reproduced B failure and a restored C, plus offline report reproduction. |

For every phase keep a private run sheet with UTC time, run directory, CLI and Python
versions, data and suite hashes, publication revision, anonymised identity and permissions,
judge configuration and hashes, exit code, planned and observed attempts, failures by ID,
latency, usage, reviewer and conclusion. Categorise each discrepancy as source, access,
transport, agent answer, format assertion, judge or unresolved. Keep `results.json`,
`results.jsonl`, detailed reports and calibration evidence private. Share only reviewed,
redacted summaries. Retain the original evidence before retrying.

| Symptom | First check |
| --- | --- |
| Exit 2 | Check YAML syntax, the baseline file, environment variables, judge URL and model ID |
| Exit 3 or no final JSON | Follow the [diagnostic guidance](local-evaluation.md#diagnose-a-run) for identity, permissions, publication or service errors. Inspect any completed JSONL records. |
| Exit 1 | Inspect `gate.reasons`, planned and completed attempts, restrictions and individual verdicts |
| Exit 0 with gaps | Inspect `unclear`, `skipped`, per-attempt failures, comparability warnings and missing evidence explicitly |
