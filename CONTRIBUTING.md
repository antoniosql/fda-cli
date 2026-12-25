# Contributing

The project uses [OpenSpec](https://github.com/Fission-AI/OpenSpec). See the
[active change](openspec/changes/add-core-evaluation/proposal.md) and the
[local evaluation guide](docs/local-evaluation.md) before getting started.

Keep the CLI usable from a terminal with no repository or pipeline context.
The repository's own checks run offline. In an activated development environment with
recent pip, install the package and test tools with `python -m pip install -e . --group dev`.
Alternatively, `uv sync --locked` reproduces the repository's pinned development environment.
The lock file is for development. The installed command runs independently of uv.

1. For anything beyond a bug fix, open a change in `openspec/changes/<change-id>/` with
   `proposal.md`, `tasks.md` and spec deltas, and discuss it in an issue or draft PR first.
2. Keep requirements testable: every requirement has at least one scenario, and every scenario
   has a test that names it (`# R13 scenario`).
3. Before pushing, run `ruff check .`, `ruff format --check .`, `python -m mypy` and `python -m pytest`.
4. Never commit real answers, tokens or tenant identifiers. Example data must be fictitious.

For new assertion types, add the parameters to `suite/models.py`, a checker registered with
`@register("<kind>")` in `assertions/`, tests, and regenerate `schema/suite.v1.json`.
