# AGENTS.md

Guidance for coding agents (Claude Code, GitHub Copilot, Codex) working in this repository.

## What this is

fda-cli is a Python 3.11+ CLI for testing **published Microsoft Fabric Data Agents**. It runs
YAML suites over MCP, evaluates answers, measures stability and compares runs against an
optional local baseline. The terminal, output files and exit codes are the public interface.
Users manage publishing and automation.

- Specification (source of truth for intent): `docs/specification.md`
- Work in progress: `openspec/changes/add-core-evaluation/` and `openspec/changes/add-evaluation-metrics/` (`proposal.md`, `tasks.md`, deltas)
- Later versions: `docs/roadmap.md`

## Spec-driven workflow (OpenSpec)

1. Read the active change's `proposal.md` and `tasks.md` before writing code.
2. Implement tasks in order; tick them in `tasks.md` as they are done.
3. Every requirement scenario has a test that names it in a comment (`# R13 scenario`).
4. New behaviour that is not in a spec delta goes into a new change first, not straight into code.
5. When a change is complete, archive it (`openspec archive <change-id>`) so its deltas move into
   `openspec/specs/`.

## Architecture

```
cli.py            argparse commands; exit codes in exit_codes.py (0 ok, 1 gate, 2 config, 3 infra)
config.py         fda-cli.yaml (pydantic, ${ENV} expansion, no secrets)
suite/            models (schema), loader (file:line errors), importer (Microsoft CSV)
targets/          base protocol, fake (tests), mcp_remote (Fabric MCP endpoint)
assertions/       registry + numeric, text, refusal, latency, judge, scored, query
judges/           independent chat transport and built-in rubric and factual scorers
metrics.py        attempt rates, pairwise agreement and evaluator fingerprints
calibration.py    replay local answers and compare judges against reviewed labels
runner.py         concurrency, repeat + policy aggregation, budget, fatal errors
baseline.py       comparison, configurable thresholds and explicit local baseline updates
results.py        results.json (including the decision) + results.jsonl (incremental)
reporters/        standalone Markdown and JUnit
suggest/ fabric/ exporters/   placeholders for diagnostics and optional adapters
```

## Rules

- Calls to Fabric or Foundry go through an adapter in `targets/`, `fabric/` or `exporters/`.
  Those APIs are in preview: keep their shapes out of the core.
- Never log tokens. Keep answers and answer-derived values out of JUnit and default Markdown
  reports. Only explicit `--details` or `report.comment_details` enables Markdown answer excerpts.
  Example data is fictitious.
- Deterministic assertions first; `llm_judge` only where the answer cannot be checked otherwise.
  Unparseable judge output is `unclear`, never pass or fail.
- Keep judge requests in `judges/` and independent of Fabric credentials. Changes to the
  model, endpoint, protocol, effective settings or prompt change `judge_hash` and invalidate
  relative thresholds for that comparison.
- After editing `suite/models.py`, run `python scripts/gen_schema.py` and commit
  `schema/suite.v1.json`.
- Prefer commands that exit: `python -m pytest`.

## Commands

```bash
python -m pip install -e . --group dev
python -m pytest
ruff check . && ruff format --check .
python -m mypy
fda-cli validate --config examples/quickstart/fda-cli.yaml
fda-cli report examples/quickstart/sample-results.json
```

## Open questions (resolve in the spike, task group 0)

- Does the MCP tool return the generated query or only text? (`AgentResponse.steps`)
- Can MCP calls share a conversation thread? (R7)
- How do permissions and row-level security affect the same questions under different identities?
