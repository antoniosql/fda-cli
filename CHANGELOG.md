# Changelog

All notable changes follow [Keep a Changelog](https://keepachangelog.com/) and semantic versioning.

## [Unreleased]

### Added

- Scoped numeric checks with explicit labels, periods, units and optional locale.
- Built-in `geval` and `factual_correctness` checks with explicit thresholds.
  Factual precision, recall and F1 reuse the evidence for each answer. Recalibrate
  scored suites and save a new reviewed baseline, as numerical results can change.
- Run `fda-cli` directly after installation. Use `--env-file .env` for local settings.
  Variables already in the shell take precedence.
- Attempt pass rates, agreement on repeated verdicts and scoped figures, and judge usage.
- `calibrate` replays labelled answers, reports agreement and error rates, and saves
  a private record of disagreements. The example labels still need human review.

- YAML validation, CSV import, deterministic assertions and an optional judge compatible
  with Microsoft's `critic_prompt`. The MCP target still needs verification against Fabric.
- Repeated evaluations, stability flags, question budgets and configurable thresholds.
- A [local evaluation guide](docs/local-evaluation.md) and a [simulated result](examples/quickstart/sample-results.json)
  for trying Markdown and JUnit reports offline.

### Changed

- The [judge connection](docs/local-evaluation.md#use-a-judge) now works with hosted
  Chat Completions endpoints and native Ollama chat. Replace the previous judge block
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

- Markdown regenerated from `results.json` retains the original threshold decision.
  Older files without a recorded decision show it as unavailable.
- Default Markdown and JUnit hide raw failure details that could contain business data.
