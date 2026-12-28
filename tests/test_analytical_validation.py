"""Offline suite and schema contracts for the analytical checks (R42)."""

import pytest
from jsonschema import Draft202012Validator
from pydantic import ValidationError

from fda_cli.cli import main
from fda_cli.suite.loader import load_suites
from fda_cli.suite.models import AssertionSpec, Suite

SUITE = """version: 1
agent: sales
cases:
  - id: markets
    question: Which markets led sales?
    expect:
"""


@pytest.mark.parametrize("command", [["validate"], ["run", "--agent", "sales", "--env", "lab"]])
def test_invalid_analytical_checks(command, tmp_path, write, monkeypatch, capsys):
    # R42 scenario: Reject invalid analytical checks offline
    def offline(*args, **kwargs):
        pytest.fail("invalid cases must be rejected before credentials, targets or judges")

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("fda_cli.auth.make_credential", offline)
    monkeypatch.setattr("fda_cli.targets.mcp_remote.McpRemoteTarget", offline)
    monkeypatch.setattr("fda_cli.cli._evaluation_context", offline)
    write(
        "fda-cli.yaml",
        "version: 1\nagents:\n  sales:\n    suites: markets.yaml\n"
        "    environments:\n      lab: {workspace_id: test, data_agent_id: demo}\n",
    )
    invalid = [
        "ranking: []",
        "ranking: [México, ' **MEXICO** ']",
        "set: ['New York', 'new   york']",
        "set: {values: [Spain], column: '   '}",
        "table_cell: {column: Sales, value: 10}",
        "table_cell: {row: Spain, column: Sales, value: .inf}",
        "table_cell: {row: Spain, column: Sales, value: 10, abs_tol: -1}",
        "numeric_range: {min: 20, max: 10}",
        "numeric_range: {min: .nan, max: 10}",
        "numeric_range: {min: true, max: 10}",
        "numeric_range: {min: 0, max: 10, scope: {period: Q5 2025}}",
        "percentage_change: {from_value: 0, to_value: 100}",
        "percentage_change: {from_value: -1, to_value: 100}",
        "percentage_change: {from_value: 5}",
        "percentage_change: {value: 20, from_value: 10, to_value: 12}",
        "percentage_change: {value: 20, rel_tol: -0.1}",
        "date_interval: {start: '2025-02-29', end: '2025-03-31'}",
        "date_interval: {start: 2025-02-29, end: 2025-03-31}",
        "date_interval: {start: 2025-03-01, end: 2025-02-28}",
        "date_interval: {start: 2025-01-01, end: 2025-02-28, unknown: PRIVATE}",
    ]
    write("markets.yaml", SUITE + "".join(f"      - {check}\n" for check in invalid))
    assert main(command) == 2
    errors = capsys.readouterr().err
    for index, check in enumerate(invalid):
        line = SUITE.count("\n") + index + 1
        kind = check.partition(":")[0]
        assert any(
            f"markets.yaml:{line}:" in error and f"cases.0.expect.{index}.{kind}" in error
            for error in errors.splitlines()
        ), check
    assert "PRIVATE" not in errors


def test_valid_shorthands_and_yaml_dates(write):
    # R42 scenario: Reject invalid analytical checks offline
    suite = write(
        "markets.yaml",
        SUITE
        + """      - ranking: [Spain, France]
      - set: []
      - set: {values: [France, Spain], column: Market}
      - table_cell: {row: Spain, column: "2025", row_header: Market, value: 720.50}
      - numeric_range: {min: 0, max: 0, scope: {metric: sales}}
      - percentage_change: {from_value: 80, to_value: 60, abs_tol: 0.1}
      - percentage_change: {value: -25}
      - date_interval: {start: 2024-02-29, end: "2024-03-31"}
      - numeric: 10
""",
    )
    assert main(["validate", str(suite), "--config", "missing.yaml"]) == 0
    [case] = load_suites([suite]).cases
    for shorthand in case.expect[:2]:
        long_form = {shorthand.kind: {"values": shorthand.params.values}}
        assert shorthand == AssertionSpec.model_validate(long_form)
    assert not case.needs_judge
    assert case.expect[-2].model_dump(mode="json", exclude_none=True) == {
        "date_interval": {"start": "2024-02-29", "end": "2024-03-31"}
    }


def test_analytical_schema():
    # R42 scenario: Reject invalid analytical checks offline
    validator = Draft202012Validator(Suite.model_json_schema())
    case = {
        "id": "test",
        "question": "Markets?",
        "expect": [
            {"ranking": ["Spain", "France"]},
            {"ranking": {"values": ["Spain"], "column": "Market"}},
            {"set": []},
            {"set": {"values": ["Spain", "France"], "column": "Market"}},
            {"table_cell": {"row": "Spain", "column": "2025", "value": 10}},
            {"numeric_range": {"min": -1, "max": 10}},
            {"percentage_change": {"value": -25}},
            {"percentage_change": {"from_value": 80, "to_value": 60}},
            {"date_interval": {"start": "2024-02-29", "end": "2024-03-31"}},
        ],
    }
    validator.validate({"version": 1, "agent": "sales", "cases": [case]})
    for invalid in [
        {"ranking": []},
        {"set": [], "ranking": None},
        {"set": ["  "]},
        {"table_cell": None},
        {"numeric_range": None},
        {"percentage_change": None},
        {"date_interval": None},
        {"table_cell": {"row": "Spain", "value": 10}},
        {"numeric_range": {"min": 1}},
        {"percentage_change": {"from_value": 10}},
        {"percentage_change": {"value": 10, "from_value": 10, "to_value": 11}},
        {"date_interval": {"start": "2024-02-29"}},
    ]:
        with pytest.raises(ValidationError):
            AssertionSpec.model_validate(invalid)
        assert not validator.is_valid(
            {"version": 1, "agent": "sales", "cases": [{**case, "expect": [invalid]}]}
        ), invalid
