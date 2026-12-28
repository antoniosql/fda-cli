# Specification for evaluating Microsoft Fabric Data Agents

Dec 17, 2026 · @Antonio Soto

## Purpose

**fda-cli** is an open source Python CLI for testing published Microsoft Fabric Data Agents.
A developer can define reproducible questions, verify analytical answers, measure how
consistently the agent responds and detect regressions against a saved evaluation.

A change to instructions, example queries, a semantic model or the underlying data may improve
one answer while breaking another. The CLI makes the effects visible at the level of a
business question. A user can run it from a laptop, repeat it after a change, or call the
same commands from an existing process.

The [core change](../openspec/changes/add-core-evaluation/proposal.md) and its
[checklist](../openspec/changes/add-core-evaluation/tasks.md) track v0.1 implementation.
The [evaluation extensions](#evaluation-extensions) have a separate
specification and checklist. The [local guide](local-evaluation.md) describes the
commands in the v0.1 release candidate.

## Product boundaries

| Responsibility | Owner |
| --- | --- |
| Define cases, expected answers, severity and acceptable variation | User, through configuration and YAML |
| Validate, execute, score, aggregate and compare | fda-cli |
| Select and publish the version to test, provide permissions and control data changes | User or existing deployment process |
| Save a reviewed reference, choose another comparison file or run without one | User, through CLI commands |
| Produce summaries, detailed evidence and process exit codes | fda-cli |
| Set schedules, retain artifacts, post comments or decide whether to promote a version | Calling process |

A first evaluation requires a published agent, an identity that can read the relevant data,
and a suite. Offline validation, CSV import, report rendering and baseline selection work with
local files alone. Git, a hosted runner and an LLM judge are optional. No agent definition,
workspace or data source is created, modified or published by the CLI.

The product focuses on Fabric Data Agents. General agent orchestration, evaluation of
unrelated agent platforms and red teaming are outside the current scope.

## Goals for v0.1

1. A user with a published agent can validate and evaluate a first suite from a terminal
   in under 30 minutes. Include a deterministic path with no judge dependency.
2. A reader can identify failed, improved and unstable cases from the report and inspect
   the attempts that led to a verdict. A saved evaluation is reviewable offline.
3. Users can repeat the same cases with an explicit reference and retain the original
   results. A first run still provides meaningful absolute checks.
4. Target 50 questions with concurrency 4 in under 15 minutes. Measure this with a real
   endpoint before treating it as a performance commitment.

## Architecture

```mermaid
flowchart LR
  S["YAML suites and configuration"] --> V["Validate and select cases"]
  V --> R["Run and repeat"]
  R <-->|MCP| A["Published Fabric Data Agent"]
  R --> E["Assertions and aggregation"]
  E -.->|When needed| J["Optional judge"]
  J -.-> E
  E --> I["Incremental JSONL"]
  E --> C["Compare and apply thresholds"]
  B["Optional local baseline"] --> C
  C --> O["Terminal and exit code"]
  C --> F["results.json"]
  F --> P["Markdown and JUnit"]
  F -.->|Explicit baseline update| B
```

The Python process runs outside Fabric. `run` queries only the published version at the
configured endpoint. A local change to a draft cannot be evaluated through that endpoint
until the corresponding version is published. A Git commit, if recorded, describes the
calling process and does not prove which agent definition was served.

### Platform contracts

- The [Fabric MCP endpoint](https://learn.microsoft.com/en-us/fabric/data-science/data-agent-mcp-server)
  is `https://api.fabric.microsoft.com/v1/mcp/workspaces/{workspace_id}/dataagents/{data_agent_id}/agent`.
  Azure Identity obtains a token for `https://api.fabric.microsoft.com/.default`. The MCP
  adapter discovers the agent tool and maps its response to text, latency and optional steps.
- [Microsoft's evaluation format](https://learn.microsoft.com/en-us/fabric/data-science/evaluate-data-agent)
  supplies the CSV column names and the three placeholders used by the optional judge.
- Answers depend on the caller's permissions, including row-level security. Use an identity
  representative of the question being evaluated. Isolate references for different roles.
- Preview API behaviour belongs behind an adapter with contract tests. Real responses must
  be anonymised before they become fixtures. Treat returned answers as business data.

## Functional requirements for v0.1

Requirement numbers remain stable across releases. The core requirements use OpenSpec
scenarios under [the five core capabilities](../openspec/changes/add-core-evaluation/specs/).

### Suites

**R39 · Project initialisation.** The installed command SHALL create an offline
starter project with one deterministic case, an environment template and configuration.
Refuse file conflicts with exit 2 before creating any project files. Leave `.env` intact.

**R1 · Schema validation.** The CLI SHALL validate suite contents before sending a question.
An unknown key produces exit code 2 with the file, line and key. `validate` requires no
connection to Fabric.

**R2 · Case selection.** The CLI SHALL support suite files and directories for validation and
selection by agent, tags and severity for execution. Combining `--tags sales --severity critical`
selects critical cases tagged `sales`. Within each filter, any supplied value can match.

**R3 · Ground-truth import.** The CLI SHALL convert CSV columns `question` and
`expected_answer` into YAML cases with unique IDs. Each nonempty question starts with one
`llm_judge` expectation. Users can replace it with a deterministic check.

### Execution

**R4 · Published agent over MCP.** The CLI SHALL send each question to the configured endpoint
using Azure Identity. When the endpoint reports an unpublished agent, stop with code 3 and
explain the publication prerequisite. The [live service principal test](live-validation.md#service-principal-smoke-test-on-2026-12-27)
verified access with a client secret.

**[R38 · Application identity](../openspec/specs/application-identity/spec.md).**
Explicit service principal mode requires tenant and client IDs and an application
secret or certificate. Missing credentials stop the run with exit 3 before MCP.

**R35 · Run-scoped MCP transport.** The adapter SHALL initialise and discover tools
once per healthy session. Concurrent calls and repetitions share that session.
Only R7 follow-ups carry context from the same attempt. Correlate each reply
with its request. Replace the session after token expiry. After HTTP 401,
reacquire credentials, open a fresh
session and retry the affected operation once, independently of `run.retries`.
A second 401, a 403 or an agent 404 stops the run with exit 3. Bound retries on throttling,
timeouts and connection failures. Keep a healthy session on 429 and replace a
broken connection. Retrying an ordinary question may cause another execution.
For accepted server tasks apply R47.

**R33 · Fabric CSV export notices.** When a separate final notice follows a nonempty
answer and each filename matches an embedded CSV, the MCP adapter SHALL separate the
notice before running any assertion or judge. Otherwise preserve the text unchanged.
Private JSON and JSONL SHALL retain the evaluated `answer` and, when different, the
original text as `raw_answer`. Exclude attachment contents and metadata. Never include
`raw_answer` in terminal output, Markdown or JUnit.

**R5 · Repetitions and stability.** The CLI SHALL execute a case `repeat` times and aggregate
attempts using `all`, `majority` or `any`. A case with two passes and one failure under
`majority` passes and is flagged as unstable. The report shows the attempt statuses.

**R6 · Budget, concurrency and retries.** The CLI SHALL limit concurrent questions, retry
transient failures with backoff and respect `Retry-After` on HTTP 429. Each user question consumes
one unit of `run.max_questions`. Transport retries and judge calls do not consume this budget.

**[R7 · Conversations and follow-up questions](../openspec/specs/conversations/spec.md).**
Execute the user questions in `turns` in order, followed by `question`. Carry actual
cleaned replies forward within this attempt. Evaluate the final response only.
Reserve the whole conversation before starting it. Preserve earlier exchanges
in private evidence and keep them isolated between attempts. For comparisons
match the complete user sequence and evaluation settings. See the
[conversation guide](conversations.md).

**R34 · Budgeted repetitions.** The runner SHALL allocate attempts in selected suite
order before scheduling work. If the budget runs out, keep the completed attempts,
mark a partially executed case `incomplete` under every policy, mark subsequent cases
`not_run` and exit 1. This applies even when every case started. An incomplete case
cannot count as a pass or a fix. Report the shortfall and count only calls started
in `usage.questions_asked`. On failure or cancellation, stop queued calls, drain
outstanding work and close the target. Close the target on successful completion too.

### Evaluation

**R9 · Deterministic assertions.** The CLI SHALL check numeric values, text, patterns,
refusals and latency locally. The amount `19.968.887,95 €` matches `19968887.95` with
a relative tolerance of `0.001`. A failed assertion fails its attempt.

**R37 · Local refusal recognition.** The CLI SHALL recognise common English and
Spanish refusals, including unavailable data and access limitations. Zero values,
empty results and ordinary negative facts alone do not indicate a refusal.
Only an unmatched `refusal: true` check can fall back to a configured judge.

**R10 · Optional judge.** The CLI SHALL evaluate semantic equivalence with a configured
model. Prompts must include `{query}`, `{expected_answer}` and `{actual_answer}`. An
unparseable response becomes `unclear` and counts as neither a pass nor a failure.
Record the model ID and judge fingerprint with the evaluation.

**[R11 · Generated queries](../openspec/specs/generated-queries/spec.md).**
The CLI SHALL [check literal fragments](generated-queries.md) within each
generated SQL, DAX or KQL query supplied with the final MCP response. Support
embedded text resources and explicitly tagged query steps. Never execute these
queries or derive them from the answer. Skip both kinds of check when evidence
is missing or incomplete. Report counts without exposing queries or fragments.
Optionally fail the run on skipped checks. Require comparable evidence for
every repetition before including a case in relative comparisons.

**[R29 · Independent judge connection](../openspec/specs/judge-transport/spec.md).**
The [judge](local-evaluation.md#use-a-judge)
SHALL use the selected model and exact HTTP endpoint, independently of the Fabric
identity. Support Responses, Chat Completions and native Ollama chat, optional bearer authentication
through a named variable, optional temperature and explicit JSON mode for scored checks.
Use the same connection for the binary judge, refusal fallback, G-Eval, factual correctness
and calibration. Never store the key or endpoint in results. Include the endpoint,
model, resolved protocol, effective model settings and prompts in the judge fingerprint.

**R32 · Responses and protocol selection.** With `judge.protocol` omitted or set to
`auto`, the CLI SHALL recognise `/responses` and `/api/chat` at the end of the URL
path, ignoring trailing slashes, and otherwise select Chat Completions. An explicit
protocol overrides detection. Responses requests SHALL use non-streaming `input`,
`store: false` and, only for scored checks with JSON mode enabled, `text.format`.
Read completed assistant text independently of reasoning items, count reported tokens
and return `unclear` for incomplete, refused or unusable judge output.

### Comparison and thresholds

**R12 · Compare runs.** The CLI SHALL match cases by stable ID against an optional reference.
A case that used to pass and now fails is a regression. A previously failing case that passes
is fixed. Report still failing, still passing, new and unstable cases separately. An explicit
`--baseline` takes precedence over the agent's default file for this run.

**R13 · Evaluation thresholds.** The CLI SHALL return 1 for a breached threshold. Absolute
rules include failing critical cases and optionally unstable critical cases. Relative rules
limit new failures and the pass-rate drop. A drop from 92% to 88% breaches a three-point
limit. Without a baseline, or when the reference judge fingerprint changes,
warn the user and apply absolute rules only.

**R14 · Choose a baseline.** The CLI SHALL copy a selected result to a per-agent file only
when explicitly asked with `baseline update --from`. The default path is
`.fda-cli/baselines/<agent>.json` beside the configuration file. A user can configure
`baseline.path` or pass `--dir` to the update command. The caller chooses when to replace
the file. No branch name, remote repository or artifact service is required.

### Reporting

**R36 · Actionable diagnostics.** Offline `validate` SHALL warn on stderr with
the suite file and case ID when a valid case contains `query_*` assertions or
prior `turns`. Explain when query evidence is needed and show the planned
question count of each conversation. These
warnings leave the exit code at 0. At run time, distinguish
input, authentication, permissions, transport and tool errors. Identify failed or
unclear check types and direct the user to private evidence. Exclude credentials,
answers and raw server errors from diagnostics. Preserve the [CLI exit codes](#cli-contract).

**R15 · Evaluation outputs.** The CLI SHALL display case counts, instability, the threshold
decision and the report location in the terminal. It SHALL retain completed cases as JSONL
and save reports and the final evaluation as local files.

| File | Contract |
| --- | --- |
| `results.json` | Authoritative run metadata, usage, cases, attempts, answers, assertion verdicts, comparison and original threshold decision |
| `results.jsonl` | A record per completed case, flushed before the final comparison |
| `report.md` | Standalone summary with attempts, regressions, fixes, instability and warnings |
| `junit.xml` | One test per case. Errors and failures are distinguished. Report `unclear`, `skipped`, `not_run` and `incomplete` as skipped, with completed/requested attempts for `incomplete` |

`report` renders stored evidence without new questions, credentials or a baseline lookup.
A saved decision includes its warnings, reasons and comparison rate. Older files without
that decision show it as unavailable. Markdown can include answer excerpts on explicit
request. By default neither Markdown nor JUnit includes raw answers, extracted values,
judge replies or target error text.

## Evaluation extensions

The [evaluation metrics change](../openspec/changes/add-evaluation-metrics/proposal.md)
covers five v0.1 requirements. The [usage guide](analytical-evaluation.md) demonstrates
each feature. The [checklist](../openspec/changes/add-evaluation-metrics/tasks.md) tracks
live service verification and human review of the calibration set.

| Requirement | Contract | Acceptance example |
| --- | --- | --- |
| [R24 · Scoped numbers](../openspec/changes/add-evaluation-metrics/specs/evaluation/spec.md#requirement-scoped-numeric-assertions-r24) | Bind a number to the requested metric, period, unit and filter labels in one statement. Keep plain `numeric` unchanged. | A correct amount attached to 2024 cannot satisfy a 2025 check. |
| [R25 · G-Eval](../openspec/changes/add-evaluation-metrics/specs/evaluation/spec.md#requirement-semantic-evaluation-with-g-eval-r25) | Evaluate correctness and completeness separately with versioned rubrics, a shared reference and explicit thresholds. | An answer can state the correct trend and still fail to explain it. |
| [R26 · Factual correctness](../openspec/changes/add-evaluation-metrics/specs/evaluation/spec.md#requirement-factual-correctness-r26) | Score support and coverage against the reference using precision, recall or F1. | An answer with one of two expected facts can have perfect precision and only half the recall. |
| [R27 · Consistency](../openspec/changes/add-evaluation-metrics/specs/reporting/spec.md) | Report attempt pass rate, pairwise verdict agreement and equality of comparable numeric values alongside the case pass rate. | Two passes and one failure give 2/3 successful attempts and 1/3 agreeing pairs, even if the case passes. |
| [R28 · Calibration](../openspec/changes/add-evaluation-metrics/specs/calibration/spec.md) | Run judges against frozen answers with human labels. Report agreement, coverage, false accepts, false rejects and usage per evaluator. | Review at least 20 labelled records with no new Fabric calls. |

The [design](../openspec/changes/add-evaluation-metrics/design.md) defines the
YAML, adapters, score handling, result schema, comparison rules and calibration command.
Both external evaluators are optional. A high score cannot compensate for a failed
deterministic check. Agreement with a curated reference cannot establish which data the
agent actually read.

**[R30 · Built-in scoring](../openspec/specs/built-in-scoring/spec.md).** The standard installation includes both rubric and factual
checks. See the [score definitions](analytical-evaluation.md#score-an-explanation).
Independent directions measure claim support in the answer and coverage of the reference.
Share each direction only within an attempt or calibration record. Compare unrounded scores.

## Advanced evaluation in v0.2 development

**[R40 · Versioned references](../openspec/specs/versioned-references/spec.md).**
For opted-in scoped numeric checks, select the [approved figure](versioned-references.md)
once at run start. Support original, latest and inclusive historical selection.
Missing or conflicting evidence yields `unclear`. Compare only eligible pairs and
distinguish a data change, an outdated suite expectation and an agent regression.
Preserve the absolute rules, private evidence and offline decision.

**[R41 · Benchmark drafting](../openspec/changes/add-benchmark-drafting/specs/benchmark-drafting/spec.md).**
Produce [reviewable questions and scoped checks](benchmark-drafting.md) from
selected material. Model calls require explicit opt-in. Export only approved
cases with independent evidence into a new suite. Edits invalidate approval.
For the [paired pilot](../openspec/specs/benchmark-pilot/spec.md), record
owner time by activity and [compare manual and assisted checks](benchmark-pilot.md)
against a common control. Report accuracy and coverage alongside effort.
Keep synthetic measurements distinct from observed sessions.

**[R42 · Analytical checks](../openspec/specs/analytical-checks/spec.md).**
Evaluate [structured answers](analytical-evaluation.md#check-rankings-and-table-cells)
locally. Select evidence by labels and format before comparing with the expected value.
Missing or mismatched evidence fails. Ambiguous readings are `unclear`. Keep extracted
values private and require compatible checks for relative thresholds and metric deltas.

**[R43 · Dynamic references](../openspec/specs/dynamic-references/spec.md).**
For `numeric.reference.selection: query`, resolve the expected number from a
[reviewed SQL, DAX or KQL catalog](dynamic-references.md) supplied explicitly with
`--reference-queries`. Validate offline. Read each selected source once before
asking questions. Fail closed on missing or ambiguous observations. Require matching
query, destination, identity, visibility, snapshot and amount for relative comparisons.

**[R44 · Consistency across paraphrases and languages](../openspec/specs/variant-consistency/spec.md).**
Compare [equivalent questions](variant-consistency.md) within an agent run. Count
same-language and cross-language pairs separately. Report agreement on decisive
verdicts and stable observed values, the eligible counts and the affected case IDs.
An optional rule fails the run on a demonstrated disagreement. Keep the existing
per-case verdicts, reference reads, budgets and baseline comparisons.

**[R45 · Identity and row-level security comparisons](../openspec/specs/identity-comparison/spec.md).**
Use a [reviewed plan](identity-comparison.md) to bind distinct credentials to
one published target and the same questions. Match an unfiltered count at
the source under each identity before asking the agent. Require every attempt
to satisfy its profile's expectations. Compare numeric outcomes across profiles,
isolate baselines and keep credentials and observations out of shared summaries.

**[R46 · Response time distributions and regressions](../openspec/specs/response-performance/spec.md).**
Measure valid target response times across attempts and report coverage, mean,
median, nearest-rank p90, p95 and p99, population standard deviation, coefficient
of variation and the five slowest cases. Apply optional [p95 limits](performance-and-recovery.md)
to the whole run and to the relative change over compatible cases separately.
Retain the original decision for offline reports.

**[R47 · Recover accepted MCP tasks](../openspec/specs/task-recovery/spec.md).**
Negotiate task execution only on compatible tools. Within one attempt use the
accepted ID to poll and retrieve the final answer across temporary failures.
Preserve the deadline, credential and question budget. Never resubmit accepted
work or an ambiguous submission. Keep IDs in memory and report aggregate counts.

## Suite and configuration contracts

A suite declares `version: 1`, the logical `agent` key and a nonempty `cases` list.
See the [example suite](../examples/quickstart/tests/agents/sales/core.yaml), generated
[JSON Schema](../schema/suite.v1.json) and [assertion examples](local-evaluation.md#write-a-useful-check).
The loader uses the Pydantic models and resolves suite defaults before execution.

| Case field | Use |
| --- | --- |
| `id` | Required stable kebab-case identifier, unique within the agent |
| `question` | Required natural-language question, phrased as a user would ask it |
| `consistency` | Optional `group` ID and `language` tag for equivalent questions in the same agent |
| `expect` | Required list of assertions. A skipped assertion supplies no evidence |
| `expected_answer` | Required shared reference for `geval` and `factual_correctness` |
| `severity` | `critical`, `major` (default) or `minor` |
| `tags` | Filter labels combined with suite defaults |
| `repeat`, `policy` | 1–10 attempts, default 1. The default policy is `majority` |
| `source` | Optional data source descriptor for diagnostics |
| `reference_query` | Optional SQL, DAX or KQL metadata. The CLI does not execute it |
| `turns` | Optional ordered list of nonblank previous user questions. Each repetition executes the list and the final `question` |

| Assertion | Interpretation |
| --- | --- |
| `numeric` | Match a normalised number within absolute or relative tolerance. Select `any` or `first` with `pick`, or bind a value with `scope`. A scoped `reference` can supply the expected value |
| `ranking`, `set` | Match the exact distinct labels in a list or named table column. Only `ranking` requires the expected order |
| `table_cell` | Compare a number where a row label and column header intersect in a Markdown table |
| `numeric_range` | Require one amount within inclusive bounds, optionally with `scope` |
| `percentage_change` | Check a signed percentage against a direct value or a change calculated from two figures |
| `date_interval` | Require one explicit interval with the exact start and end dates in ISO format |
| `contains`, `not_contains` | Match strings with `all` or `any`, ignoring accents and case by default |
| `regex` | Search the evaluated answer using a Python regular expression |
| `refusal` | Identify whether the agent declined to answer |
| `max_latency_s` | Check the measured latency in seconds |
| `llm_judge` | Compare with `expected_answer`, optionally using a custom prompt |
| `geval` | Score correctness or completeness with an explicit threshold |
| `factual_correctness` | Score factual precision, recall or F1 against the case reference |
| `query_contains`, `query_not_contains` | Match or exclude fragments in a generated query, optionally filtered by `language` (R11) |

The pass rate divides passing cases by cases with status `pass`, `fail` or `error`.
`unclear`, `incomplete`, `not_run` and `skipped` stay visible outside that denominator.
An unstable case is counted according to its aggregated status. With no decisive
cases the case pass rate is unavailable. The attempt pass rate includes decisive
attempts from incomplete cases. A perfect attempt pass rate can coexist with exit 1.

### Minimal configuration

```yaml
version: 1
agents:
  sales:
    suites: tests/agents/sales
    environments:
      local:
        workspace_id: ${FDA_CLI_WORKSPACE_ID}
        data_agent_id: ${FDA_CLI_SALES_AGENT_ID}
```

Suite and default baseline paths are relative to the configuration file. Output paths and
explicit file arguments are relative to the working directory. Fabric credentials are resolved by
Azure Identity using `default`, `cli` or `service_principal`. The [full example](../examples/quickstart/fda-cli.yaml)
shows optional judge settings, run limits, thresholds, baseline and report options.

| Setting | Default |
| --- | --- |
| Concurrency, question budget, timeout, retries | 2, 200, 120 seconds, 3 |
| `judge.protocol`, `judge.json_mode` | `auto`, `false` |
| `judge.temperature` | Omitted for Responses, 0 for other protocols. Set `null` to omit it for any protocol |
| `gate.fail_on_critical`, `gate.fail_on_unstable_critical` | `true`, `false` |
| `gate.fail_on_inconsistent` | `false`. Enable to fail on a verdict or value disagreement within a group |
| `gate.fail_on_missing_query` | `false`. Enable to fail on any skipped generated query check |
| `gate.max_drop_pp`, `gate.max_new_failures` | 3, 0. Use `null` to disable a relative rule |
| `gate.max_p95_latency_s`, `gate.max_latency_regression_pct` | Both `null`. Optional limits in seconds and percent respectively |
| `baseline.store`, `baseline.path` | `file`, `.fda-cli/baselines`. Legacy `artifact` and `git` values are accepted. External storage is managed by the caller |
| `report.comment_details` | `false`. This existing key controls Markdown answer excerpts during a run |

## CLI contract

**[R31 · Installed CLI](../openspec/specs/installed-cli/spec.md).** The package provides the `fda-cli` console script. Configuration
commands accept an explicit `--env-file` for one invocation. Shell variables take precedence.
The CLI never searches for a settings file containing environment variables.

Examples assume the current directory contains `fda-cli.yaml`. See the [walkthrough](local-evaluation.md)
for selecting a different configuration, preparing credentials and using the optional judge.

| Command | Effect |
| --- | --- |
| `fda-cli init [directory]` | Create a starter project in the specified or current directory |
| `fda-cli validate [paths]` | Validate suites offline. Use `--references` for approval history and `--reference-queries` for a reviewed query catalog |
| `fda-cli import ground_truth.csv --agent sales` | Create a suite for review |
| `fda-cli benchmark draft`, `review`, `export` | Prepare and review local material, then create a suite of approved cases |
| `fda-cli benchmark time --out FILE` | Time one manual or assisted session by activity |
| `fda-cli benchmark pilot PLAN --out DIR` | Compare time, verified coverage and check accuracy offline |
| `fda-cli run --agent sales --env local` | Evaluate a published agent. Optional flags include `--tags`, `--severity`, `--references`, `--reference-queries`, `--baseline`, `--out` and `--details` |
| `fda-cli identities validate PLAN` | Check the profiles, source control and matching questions offline |
| `fda-cli identities run PLAN --out DIR` | Run the approved control and questions under each profile within one question budget |
| `fda-cli identities report DIR/comparison.json` | Render Markdown or `--format junit` offline |
| `fda-cli calibrate reviewed.yaml` | Replay fixed answers using configured judges, with aggregate and private calibration reports |
| `fda-cli baseline update --from out/results.json` | Save the chosen reference |
| `fda-cli report out/results.json --format md` | Render Markdown offline. Use `--format junit` for XML |

| Exit code | Meaning |
| --- | --- |
| 0 | Command completed successfully. For `run`, configured thresholds were met |
| 1 | Threshold breached or question budget exhausted |
| 2 | Invalid configuration, suite or command input |
| 3 | Infrastructure failure, such as authentication failure or an unpublished agent |

A successful `report` command returns 0 even when it renders a failed evaluation. A caller
that needs an evaluation decision should use the original `run` exit code or read the saved
`gate` object.

## Implementation and verification

- Python 3.11+ with async execution. Use standard Python packaging with Hatchling, argparse for the CLI,
  Pydantic and ruamel.yaml for validation, the MCP SDK for transport and Azure Identity for
  Fabric credentials. The optional judge uses an independent HTTP client in `judges/`.
- Keep service-specific calls behind adapters. `targets/base.py` defines the asynchronous
  target and `AgentResponse`. `FakeTarget` lets tests exercise complete workflows with
  deterministic answers. `assertions/` registers checkers, `runner.py` schedules attempts,
  `baseline.py` compares runs and `results.py` preserves evidence for `reporters/`.
- Protect JSON, JSONL and baseline files using appropriate local access controls and
  retention. Keep credentials out of configuration and logs. Verify privacy using failures
  that contain sensitive text and extracted numbers.
- Use pytest, Ruff and strict mypy. Target at least 85% coverage in assertions and comparison.
  Test Python 3.11–3.13 on Linux and Windows and verify portability to macOS. Remote evaluation
  should work without Spark and without a Fabric notebook.
- Test the published endpoint using a user and a service principal. Measure latency,
  identify available query steps and record anonymised
  responses for contract tests. Exercise forced throttling, rejected credentials
  and broken connections on a local HTTP server. Keep live tests separate from
  routine offline tests.
- Calibrate the optional judge with at least 20 hand-labelled cases. Track agreement and
  usage. Measure capacity consumption before adjusting the concurrency and budget defaults.

### Acceptance for v0.1

A user can evaluate a published agent from a laptop using at least 30 repeatable questions
against a controlled data snapshot. They can save a baseline,
detect a deliberately introduced regression and verify its correction. The same saved
results can be inspected later without network access. The release includes the package,
a quickstart, a local guide and passing core and contract tests.

### Risks to interpretation

- A numeric token may refer to a different metric or year. Prefer questions with one
  unambiguous answer and use contextual checks where needed.
- Changing data, filters or identity can shift a pass rate even when the agent is unchanged.
  Keep them constant when attributing a difference to the agent.
- Incomplete attempts and skipped checks limit the evidence behind a decision. Inspect the
  counts and individual attempts before reusing a result as a reference.
- MCP and evaluation APIs may change. Contract fixtures and verification against a published
  test agent should catch changes to authentication, tool schemas and long-running requests.

## Later capabilities and requirement history

See the [roadmap](roadmap.md) for milestones and acceptance demonstrations. Future behaviour
requires a new OpenSpec change. The following identifiers retain their original meaning.

| ID | Direction |
| --- | --- |
| R18, R19 | In v0.3, propose reviewable few-shot changes for SQL or KQL and verified-answer candidates for semantic models |
| R8 | Optional native evaluation using `evaluate_data_agent`. Investigate notebook execution and available steps if this adapter is prioritised |
| R17, R21–R23 | Optional OneLake storage, Foundry export, ASSERT and OpenTelemetry adapters, unscheduled |
| R16, R20 | Retired as product requirements. PR comments and workspace deployment are responsibilities of the calling workflow |

The stable v1.0 milestone covers documented compatibility for the CLI, configuration,
suite and result formats, extension points and migration guidance.

## Related platform references

- [Data agent definition](https://learn.microsoft.com/en-us/rest/api/fabric/articles/item-management/definitions/data-agent-definition)
- [Semantic model best practices](https://learn.microsoft.com/en-us/fabric/data-science/semantic-model-best-practices)
- [Fabric Data Agent SDK](https://learn.microsoft.com/en-us/fabric/data-science/fabric-data-agent-sdk)
- [Fabric notebook API](https://learn.microsoft.com/en-us/fabric/data-engineering/notebook-public-api)
- [Foundry evaluation](https://learn.microsoft.com/en-us/azure/foundry/how-to/develop/cloud-evaluation)
- [ASSERT](https://github.com/responsibleai/ASSERT)
