# Tasks: add-core-evaluation (v0.1)

## 0. Spike (1 week)

- [x] 0.1a Query a published test agent over MCP with Azure CLI. [Two users tested](../../../docs/live-validation.md#existing-identities-on-2026-12-26).
- [x] 0.1b Verify a successful service principal call over MCP. The [RC2 lab run](../../../docs/live-validation.md#service-principal-smoke-test-on-2026-12-27) passed with a client secret.
- [x] 0.2 Record the [observed MCP response](../../../docs/live-validation.md#observed-fabric-behaviour), including whether it exposes query steps.
- 0.3 Moved to [v0.2](../../../docs/roadmap.md#v02--advanced-evaluation) with conversation support (R7).
- [x] 0.4 Compare the same questions under two existing identities. Verified full access versus denial. Spain-only row visibility still needs a restricted reader.
- [x] 0.5 Measure mean latency per question and revisit timeouts and the 15-minute target in the [lab](../../../docs/live-validation.md#observed-fabric-behaviour).
- [x] 0.6 Save a [sanitised CSV-export fixture](../../../tests/fixtures/fabric_csv.json) matching the observed MCP response shape.

## 1. Suites

- [x] 1.1 Pydantic models with strict keys and assertion shorthands (`suite/models.py`)
- [x] 1.2 Loader with file:line errors, duplicate ids and filters (`suite/loader.py`)
- [x] 1.3 CSV importer (`suite/importer.py`)
- [x] 1.4 JSON Schema generation (`scripts/gen_schema.py`)
- [x] 1.5 `validate` warns about `query_*` assertions and prior turns (R36).

## 2. Execution

- [x] 2.1 Target protocol and `FakeTarget`
- [x] 2.2 Runner: concurrency, repeat + policy, budget, fatal errors
- [x] 2.3 `McpRemoteTarget` first version (MCP SDK 2.x)
- [x] 2.4 Exercise the SDK against a [local MCP HTTP server](../../../tests/test_mcp_contract.py) and a [CSV-export fixture](../../../tests/test_mcp_remote.py).
- [x] 2.5 Share a healthy session per run. Verify token expiry and HTTP 401 renewal against the local server (R4, R35).
- 2.6 Moved to [v0.2](../../../docs/roadmap.md#v02--advanced-evaluation) with recovery of long-running MCP tasks by ID.

## 3. Evaluation

- [x] 3.1 `numeric` with es-ES / en-US normalisation
- [x] 3.2 Normalised text matching with `contains` and `not_contains`, plus `regex`
- [x] 3.3 `refusal` with patterns and judge fallback
- [x] 3.4 `max_latency_s`
- [x] 3.5 `llm_judge` with an independent model connection, unclear on unparseable output
- [x] 3.6 Calibrate the judge on 20 hand-labelled cases and report [agreement and costs](../../../docs/live-validation.md#human-reviewed-calibration-v1) using the [shared R28 tasks](../add-evaluation-metrics/tasks.md#5-calibration-r28-shared-with-core-task-36).
- [x] 3.7 Refine English and Spanish refusal detection. Verify a refusal from the published lab agent without invoking a judge (R37).

## 4. Local baselines and thresholds

- [x] 4.1 Baseline classification
- [x] 4.2 Gate rules: critical, unstable critical, budget, regressions, pass-rate drop
- [x] 4.3 Skip relative rules when the judge hash changes
- [x] 4.4 Explicit `baseline update` from a selected run
- [x] 4.5 Document file-based baselines and test two runs without Git or a pipeline

## 5. Reports and local workflow

- [x] 5.1 `results.json` and incremental `results.jsonl`
- [x] 5.2 Markdown and JUnit reports
- [x] 5.3 Summarise results and stability in the terminal
- [x] 5.4 Preserve the original threshold decision when rendering a saved result offline
- [x] 5.5 Test report privacy with numeric failures, judge replies and target errors
- [x] 5.6 Usage section: tokens of the judge, not only calls

## 6. Release

- [x] 6.1 Prepare a repeatable suite of at least 30 cases in English on a frozen dataset. See the [validation plan](../../../docs/live-validation.md) and [offline checks](../../../tests/test_live_plan.py).
- [x] 6.2 Save a local baseline, reproduce a regression on a published agent and verify the fix. See the [three-run lab results](../../../docs/live-validation.md#observed-regression-and-recovery).
- [x] 6.3 README quickstart and local evaluation guide in `docs/`
- [x] 6.4a Verify the installed starter outside the checkout in a clean Python environment. [134.4 seconds with an existing Azure CLI login](../../../docs/live-validation.md#local-client).
- [ ] 6.4b Time the 30-minute quickstart on a fresh machine including first sign-in.
- [x] 6.4c Keep the distribution name `fda-cli`. The index returned 404 on 2026-12-26. [Build and verify](../../../docs/release.md) the wheel and source archive. RC1 passed 300 tests each on Python 3.11, 3.12 and 3.13.
- 6.4d Deferred by the maintainer. Keep both distributions local. Public installation from PyPI remains unverified.

## 7. Release candidate 2

- [x] 7.1 Reproduce invalid suite patterns and incomplete judge prompts in `validate` and `run` (R1, R10).
- [x] 7.2 Reject both during suite loading with file, line and field diagnostics. Regenerate the suite schema and verify exit 2 before any service call.
- [x] 7.3 Update the version and release notes, run offline checks and verify the local wheel and source distribution.

On 2026-12-27, `0.1.0rc2` passed 315 tests on each of Python 3.11.18, 3.12.16 and
3.13.14 on Windows. The 315 tests from the source distribution also passed against
the wheel installed in a fresh Python 3.12.16 environment outside the checkout.
Both archives passed `twine check --strict`. Local checksums are in
`dist/0.1.0rc2/SHA256SUMS`. These checks used no live Fabric or judge endpoint.
