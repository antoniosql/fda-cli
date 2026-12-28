# Changelog

All notable changes follow [Keep a Changelog](https://keepachangelog.com/) and semantic versioning.

## [0.2.0.dev8] - Unreleased

### Added

- [Measure benchmark preparation](docs/benchmark-pilot.md) with `benchmark time`
  and `benchmark pilot`. Record active owner time separately from model waits
  and engineering. Check manual and assisted suites against a common control
  and compare effort, accuracy and verified coverage offline.
- The [synthetic exercise](examples/benchmark/pilot/pilot.yaml) uses two
  fictional reviewers and includes a deliberate transcription error. A timed
  study with data owners remains open.

## [0.2.0.dev7] - Local development build

### Added

- [Check generated SQL, DAX and KQL](docs/generated-queries.md) from embedded
  MCP resources or explicitly tagged steps. Match fragments within a single
  query and optionally select a language. See the [example](examples/queries/suite.yaml).
- Report evaluated, passed, failed and skipped query checks per case and run.
  Enable `gate.fail_on_missing_query` to fail a run with skipped query checks.
  Baseline comparisons require complete, compatible query evidence on both sides.

### Fixed

- Empty or incomplete query evidence now skips negative checks. Saved verdicts
  and offline reports omit query fragments, including legacy failure reasons.

## [0.2.0.dev6] - Local development build

### Added

- [Conversations and follow-up questions](docs/conversations.md). Run each
  previous question on the published agent, carry its reply into the next
  question and evaluate the final answer. Reserve complete conversations,
  isolate repetitions and compare only compatible histories.
- Private per-turn evidence and safe usage counts in reports. The
  [example](examples/conversations/suite.yaml) compares a follow-up with a
  self-contained question on fictional data.

### Fixed

- The binary judge preserves literal template fields in user questions and answers.

## [0.2.0.dev5] - Local development build

### Added

- [Response time distributions and comparisons](docs/performance-and-recovery.md).
  Inspect coverage, variability, percentiles and slow cases in saved runs.
  Optionally fail the run on a high p95 or a regression against comparable cases.
- Recover accepted [MCP tasks](docs/performance-and-recovery.md#recover-an-interrupted-task)
  after a temporary interruption during the same run. Count successful recoveries
  without saving task IDs. Live Fabric support remains unverified.

## [0.2.0.dev4] - Local development build

### Added

- [Identity and row-level security comparisons](docs/identity-comparison.md).
  Check source visibility under isolated credentials before asking identical
  questions. Compare every attempt with its profile's expectations, keep
  baselines separate and replay the comparison offline.

## [0.2.0.dev3] - Local development build

### Added

- [Consistency across paraphrases and languages](docs/variant-consistency.md).
  Compare verdicts and observed values for explicitly grouped questions, inspect
  disagreements by case ID and optionally fail the run with `gate.fail_on_inconsistent`.
- `benchmark export --group-paraphrases en` groups approved pairs for evaluation.

## [0.2.0.dev2] - Local development build

### Added

- [Dynamic numeric references](docs/dynamic-references.md) for Fabric SQL, Power BI
  DAX and Eventhouse KQL. Authorize a separate reviewed catalog with
  `--reference-queries`. Each selected source supplies one value per run.
  Relative comparisons require matching evidence and an explicit snapshot.
  SQL reads use the optional `sql` extra and Microsoft ODBC Driver 18.

## [0.2.0.dev1] - Local development build

### Added

- Six [deterministic analytical checks](docs/analytical-evaluation.md#check-rankings-and-table-cells)
  cover ordered rankings, exact sets, Markdown table cells, inclusive numeric ranges,
  signed percentage changes and ISO date intervals. The [example suite](examples/analytical/suite.yaml)
  exercises all six. Extracted evidence stays in private results.

## [0.2.0.dev0] - Local development build

### Added

- [Versioned numeric references](docs/versioned-references.md) select approved figures
  from a local history once per run. Reports distinguish restatements, outdated
  expectations and regressions. Relative thresholds use comparable pairs.
- [Benchmark drafting](docs/benchmark-drafting.md) proposes two phrasings per KPI.
  Review each question and its evidence locally. Export approved cases into a new
  suite. Model-generated paraphrases require `--use-model`.

## [0.1.0rc2] - 2026-12-27

### Fixed

- `validate` and `run` now reject invalid regular expressions and custom
  `llm_judge.prompt` templates missing required placeholders. Both commands
  exit with code 2 before contacting Fabric or the judge.

## [0.1.0rc1] - 2026-12-26

### Added

- `fda-cli init [directory]` creates a configuration, environment template and
  first deterministic case offline from the installed package. It preserves
  existing files and requires no checkout.
- Offline `validate` warnings identify cases with unsupported query checks or
  prior turns. Runtime diagnostics distinguish configuration, access, Fabric
  service and assertion failures without quoting server errors.
- Scoped numeric checks with explicit labels, periods, units and optional locale.
- Built-in `geval` and `factual_correctness` checks with explicit thresholds.
  Factual precision, recall and F1 reuse the evidence for each answer. Recalibrate
  scored suites and save a new reviewed baseline, as numerical results can change.
- Run `fda-cli` directly after installation. Use `--env-file .env` for local settings.
  Variables already in the shell take precedence.
- Attempt pass rates, agreement on repeated verdicts and scoped figures, and judge usage.
- `calibrate` replays labelled answers, reports agreement and error rates, and saves
  a private record of disagreements. See the [20 reviewed lab records](docs/live-validation.md#human-reviewed-calibration-v1)
  for agreement and cost measurements. Review the example labels for your own data.
- YAML validation, CSV import, deterministic assertions and an optional judge compatible
  with Microsoft's `critic_prompt`.
- Repeated evaluations, stability flags, question budgets and configurable thresholds.
- A [local evaluation guide](docs/local-evaluation.md) and a [simulated result](examples/quickstart/sample-results.json)
  for trying Markdown and JUnit reports offline.

### Changed

- Concurrent requests and repetitions share one healthy MCP session per run.
  The CLI discovers tools once per session and sends only the current question.
  A 401 triggers one credential renewal and retry, separate from transient retries.
  On 429 the CLI retains a healthy session while waiting to retry.
- Local refusal checks recognise common English and Spanish expressions of
  missing data or permissions. A configured judge can resolve unmatched expected refusals.
- The [judge connection](docs/local-evaluation.md#use-a-judge) now works with hosted
  or local Responses, Chat Completions and native Ollama endpoints. The default
  `protocol: auto` uses the full URL to select a request format. An explicit protocol
  overrides detection. Responses leaves temperature unset by default and sends
  `store: false`. Replace the previous judge block
  with the [quickstart configuration](examples/quickstart/fda-cli.yaml). Set
  `FDA_CLI_JUDGE_ENDPOINT` to the full POST URL and `FDA_CLI_JUDGE_MODEL` to the model ID.
  The [environment template](.env.example) includes an optional dedicated bearer key.
  Calibration no longer needs Fabric credentials.
- New results use `meta.judge_model`. Older results remain readable. All judged runs
  include the endpoint, protocol, model, effective settings and prompts in the judge
  fingerprint. Review a fresh baseline for comparisons with the new judge.
- New evaluations use result schema 2. Version 1 results remain readable. Changing a
  scoped or scored check invalidates relative comparisons for that run.
- The CLI now presents case counts, instability and thresholds in the terminal. Use
  `baseline update` to select a local reference or `run --baseline` for one comparison.
- The `fabric` extra no longer includes `fabric-cicd`. Existing workflows can invoke
  the CLI directly and consume its results and exit codes.

### Fixed

- Explicit `service_principal` authentication requires application credentials
  with a client secret or certificate. Missing credentials stop the run before
  it contacts Fabric. A user password cannot substitute for application credentials.
- Ambiguous binary verdicts and truncated or refused chat replies produce
  `unclear`. Interrupted calibrations include the failed check's requests and
  retries in the evaluator's usage without adding a verdict.
- The runner reserves repetitions in suite order. Cases cut short by the budget
  retain their attempts as `incomplete`, stay outside the case pass rate and appear as
  skipped in JUnit. A budget shortfall always fails the run, including when every
  case started. The runner stops queued work after a fatal failure and closes
  the target on completion, failure or cancellation.
- A verified Fabric CSV export notice no longer changes format checks, numeric
  parsing or judge inputs. Private JSON and JSONL retain the original text as
  `raw_answer` when it differs from the evaluated `answer`.
- Markdown regenerated from `results.json` retains the original threshold decision.
  Older files without a recorded decision show it as unavailable.
- Default Markdown and JUnit hide raw failure details that could contain business data.
