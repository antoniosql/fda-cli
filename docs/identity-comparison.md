# Compare identities and row-level security

Use `identities` to ask the same questions under distinct credentials. First
the CLI checks how many rows each caller can read directly at the source.
It then tests the published agent against a separate set of expectations for
each profile and compares the answers.

The [orders lab](../tests/live/identities.yaml) uses two readers and one
published target. Its [full](../tests/live/core/orders.yaml) and
[restricted](../tests/live/restricted/orders.yaml) suites share four cases.

| Case ID | Full reader | Spain-only reader | Expected relationship |
| --- | ---: | ---: | --- |
| `visible-orders` | 19 | 9 | Different |
| `revenue-2025` | EUR 1,060 | EUR 720.50 | Different |
| `spain-2025` | EUR 720.50 | EUR 720.50 | Same |
| `france-orders` | 5 | 0 | Different |

Validate the plan from the repository root without credentials or network calls.

```sh
fda-cli identities validate tests/live/identities.yaml --config tests/live/fda-cli.yaml
```

The lab schedules two direct reads and 14 agent questions. The full suite
repeats three of its four questions. The restricted suite asks each one once.
The comparison reserves all attempts against `run.max_questions` before
authentication. The two control reads are counted separately.

## Prepare a private plan

Start with a private copy of [the plan](../tests/live/identities.yaml).
Review the agent configuration, source, permissions and expected results
against the same controlled snapshot. Set `environment` and `snapshot` and
select case IDs in `cases`. Every profile refers to an agent key in your
[configuration](../tests/live/fda-cli.yaml). These keys can select different
suites, but must resolve to one workspace, agent item and endpoint.

```yaml
profiles:
  reader-all:
    agent: sales
    visibility: all-markets
    visible_rows: 19
    auth: {method: cli, config_dir_env: FDA_CLI_FULL_CONFIG_DIR}
  reader-spain:
    agent: spain
    visibility: spain-only
    visible_rows: 9
    auth: {method: cli, config_dir_env: FDA_CLI_RESTRICTED_CONFIG_DIR}
```

Each selected case must have the same ID and exact question in each suite.
Use fixed deterministic checks for the answer under each profile. Include a
positive content check or an explicit expected refusal. For example, combine
a numeric check with a whole-answer integer pattern and
`not_contains: {values: ["FR-"], mode: any}` to detect a forbidden order ID.
Use case IDs that are safe to share. Prior turns, external numeric references,
query-step assertions and model judges are unavailable in this command.

## Set up the source control

Set `control` to one reviewed unfiltered count on the actual protected source.
The lab's server and database are fictional. Use the same grants the reader
would normally have. A filter such as `WHERE market = 'Spain'` would manufacture
the desired subset, so the plan rejects filtered controls.

```yaml
control:
  language: sql
  server: example.datawarehouse.fabric.microsoft.com
  database: Sales
  scope: {metric: orders}
  query: SELECT COUNT(*) FROM fda_orders
```

Use the [reference adapter setup](dynamic-references.md) for the corresponding
source. SQL requires the `sql` extra and Microsoft ODBC Driver 18. DAX uses a
workspace and dataset ID with a query such as `EVALUATE ROW("Rows", COUNTROWS('Orders'))`.
KQL uses a server and database with a query such as `Orders | count`. The scope
labels the control. Omit period and filter labels. The command never executes
`reference_query` text in the suites.

For Power BI, test a reader subject to [the model's RLS rules](https://learn.microsoft.com/en-us/fabric/security/service-admin-row-level-security).
Workspace editors can see more data. DAX controls require signed-in users because
[Execute Queries](https://learn.microsoft.com/en-us/rest/api/power-bi/datasets/execute-queries-in-group)
does not support service principals on RLS-enabled models.

## Select credentials

For the lab, sign in separately to two dedicated
[Azure CLI configuration directories](https://learn.microsoft.com/en-us/cli/azure/azure-cli-configuration).
In separate setup shells, set `AZURE_CONFIG_DIR` before `az login` and verify
the intended account with `az account show`. Use an Azure CLI version that
returns `expires_on` from [get-access-token](https://learn.microsoft.com/en-us/cli/azure/account#az-account-get-access-token).
In the shell that runs the comparison point the two variables at those
existing directories.

```powershell
$env:FDA_CLI_FULL_CONFIG_DIR = "$HOME/.azure-full"
$env:FDA_CLI_RESTRICTED_CONFIG_DIR = "$HOME/.azure-spain"
```

The CLI checks the active tenant and user before and after each token request.
It rejects duplicate accounts and leaves the parent shell's active login alone.
Keep each directory dedicated to its user for the whole run.

For an application with appropriate source access, use
`auth: {method: service_principal, prefix: READER}`. Supply
`READER_AZURE_TENANT_ID`, `READER_AZURE_CLIENT_ID` and either
`READER_AZURE_CLIENT_SECRET` or `READER_AZURE_CLIENT_CERTIFICATE_PATH`.
The [application credential options](local-evaluation.md#use-a-service-principal)
take the same prefix, including the certificate password and chain flag.
Use distinct application IDs. Keep credential values outside the plan. Each
profile selects its own method independently of the ordinary `auth.method`.

## Run and interpret the comparison

After replacing the fictional source, use the reviewed plan and a fresh output
directory. This command makes live calls and consumes capacity.

```sh
fda-cli identities run orders-private.yaml --config tests/live/fda-cli.yaml --env-file .env --out out/access-a
```

All source counts must match before the first question. The CLI uses each
credential for both its direct read and its own MCP session. If the restricted
reader sees all 19 rows, the comparison stops with a source mismatch. If it sees
9 rows and the agent later returns 5 France orders, the comparison flags the
unexpected agreement with the unrestricted answer.

Every attempt must pass, even with a majority policy. Forbidden-text checks
also cover the original response when the CLI separates a CSV export notice.
For point estimates from `numeric`, `percentage_change` and `table_cell`, the
CLI compares stable readings with matching scopes and units by check order.
Unscoped numbers need a single unambiguous reading. The observed equality or
difference must agree with the relationship between the expected figures, even
within tolerance. Other checks use their profile-specific verdicts. A matching
pair of text verdicts says nothing about semantic equivalence.

| Exit | Interpretation |
| --- | --- |
| 0 | Controls and all selected checks and relationships passed |
| 1 | Budget shortfall, source mismatch, failed or unavailable evidence, unexpected relationship or threshold failure |
| 2 | Invalid input, incompatible baseline or unsafe output destination |
| 3 | Credential, source read or agent transport failure. A denial cannot establish restricted access |

## Review results and baselines

Keep `comparison.json` and `profile-N/results.json[l]` private. The terminal,
`report.md` and `junit.xml` refer to profiles by position in the plan. They
omit labels, accounts, observed amounts and answer text. A fatal interruption
can leave only incremental JSONL for the affected profile. Replay the decision
offline or explicitly save a reviewed profile as its own baseline.

```sh
fda-cli identities report out/access-a/comparison.json
fda-cli identities report out/access-a/comparison.json --format junit --out out/access-a-copy.xml
fda-cli baseline update --config tests/live/fda-cli.yaml --from out/access-a/profile-2/results.json
```

Baselines live under `baseline.path/identities/`. Selection requires the same
principal fingerprint, profile, visibility, agent, environment, target, snapshot,
control and matching source counts. An ordinary `run` uses a separate baseline.

**Limits.** Snapshot labels are operator declarations. Equal row counts can
hide different sets of rows. These checks cover only the selected questions,
conditions and forbidden terms. Include specific probes for protected rows,
review answers privately and verify policies independently at the source.
The [automated lab test](../tests/test_identity_lab.py) uses simulated readers
and local SQL views. A live Spain-only read is still pending.
