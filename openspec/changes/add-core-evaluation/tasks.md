# Tasks: add-core-evaluation (v0.1)

## 0. Spike (1 week)

- [ ] 0.1 Query a published test agent over MCP with a user (Azure CLI) and a service principal
- [x] 0.2 Record the [observed MCP response](../../../docs/live-validation.md#observed-fabric-behaviour), including whether it exposes query steps.
- [ ] 0.3 Check whether several MCP calls can share a conversation thread (decides R7)
- [ ] 0.4 Check which results differ for identities with different permissions on the same data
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
- [ ] 2.6 Handle long-running MCP task ids after a dropped connection

## 3. Evaluation

- [x] 3.1 `numeric` with es-ES / en-US normalisation
- [x] 3.2 Normalised text matching with `contains` and `not_contains`, plus `regex`
- [x] 3.3 `refusal` with patterns and judge fallback
- [x] 3.4 `max_latency_s`
- [x] 3.5 `llm_judge` with an independent model connection, unclear on unparseable output
- [ ] 3.6 Calibrate the judge on at least 20 hand-labelled cases and report agreement using the [shared R28 tasks](../add-evaluation-metrics/tasks.md#5-calibration-r28-shared-with-core-task-36)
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
- [ ] 6.4 Verify the 30-minute quickstart on a fresh machine, finalise package name and publish on PyPI
