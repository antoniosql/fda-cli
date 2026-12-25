# Project context

## Purpose

fda-cli lets people test published Microsoft Fabric Data Agents from a terminal. They define
questions in YAML, verify answers, measure stability and compare saved evaluations. The CLI
works without Git or a pipeline. The user selects the agent, credentials and reference run.

See the [specification](../docs/specification.md), [roadmap](../docs/roadmap.md),
[core v0.1 change](changes/add-core-evaluation/proposal.md) and
[evaluation metrics](changes/add-evaluation-metrics/proposal.md).

## Stack and conventions

- Python 3.11+ with async execution, Hatchling, argparse, Pydantic v2 and ruamel.yaml.
- MCP Python SDK 2.x and Azure Identity for the published agent.
- The optional judge uses its own HTTP connection, model ID and optional bearer key.
- Ruff with a 100-character line limit, strict mypy and pytest. Use English for code,
  documentation and specifications. Put guides in `docs/`.
- Use semantic versioning and record user-facing changes in `CHANGELOG.md`.

## Boundaries

- Keep suites, assertions, the runner, baseline comparison and reports testable in isolation.
  Put external service calls behind adapters in `targets/`, `judges/`, `fabric/` or `exporters/`.
- MCP queries the published version. The user manages deployment and publication.
- Files and exit codes form the automation interface. The repository's own checks test
  the Python package.
- Prefer deterministic assertions. Judge ambiguity is `unclear`. Keep the judge hash with
  results and warn when relative thresholds are inapplicable.
- Store detailed evidence in JSON and JSONL. Treat results and baselines as business data.
  Omit answer text and extracted values from shared reports by default. Never log tokens.
- Limit concurrency and questions. Compare runs with comparable data and identity, since
  permissions and row-level security can change the answer.

## Testing

Cover named scenarios with pytest and `FakeTarget`. Exercise the CLI from a temporary
directory without service access. Verify preview APIs separately with anonymised fixtures
and a published test agent. Target at least 85% coverage in the core.
