"""Exercise the CLI, comparison and private analytical evidence together."""

import json
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator
from ruamel.yaml import YAML

from fda_cli.assertions import EvalContext
from fda_cli.baseline import evaluate_gate
from fda_cli.cli import main
from fda_cli.config import GateConfig
from fda_cli.results import RunMeta, RunResult
from fda_cli.runner import Runner
from fda_cli.suite.loader import load_suites
from fda_cli.targets import FakeTarget

TABLE = """| Region | Sales |
|---|---:|
| SecretWest | 76192.50 |
| SecretEast | 68413.75 |
"""


async def test_analytical_example():
    # R42 scenario: Incorrect ranking
    # R42 scenario: Exact set and column selection
    # R42 scenario: Bind the correct table cell
    root = Path(__file__).resolve().parents[1]
    path = root / "examples/analytical/suite.yaml"
    schema = json.loads((root / "schema/suite.v1.json").read_text("utf8"))
    Draft202012Validator(schema).validate(YAML(typ="safe").load(path))
    suite = load_suites([path])
    assert not suite.problems
    table = """| Market | 2024 | 2025 |
| --- | ---: | ---: |
| Spain | 600.00 | 720.50 |
| France | 610.00 | 650.00 |"""
    answers = {
        "top-markets": table,
        "spain-revenue": "Revenue in Spain in 2025 was EUR 720.50.",
        "orders-change": "-25%",
        "campaign-dates": "2024-02-29 to 2024-03-31",
    }
    target = FakeTarget({c.question: answers[c.id] for c in suite.cases})
    results = await Runner(target, EvalContext()).run(suite.cases)
    assert len(results) == 4 and all(c.status == "pass" for c in results)

    markets = suite.cases[0]
    header, delimiter, spain, france = table.splitlines()
    for wrong, expected in (
        ("\n".join([header, delimiter, france, spain]), ["fail", "pass", "pass"]),
        (table.replace("2024 | 2025", "2025 | 2024"), ["pass", "pass", "fail"]),
    ):
        target = FakeTarget({markets.question: wrong})
        [result] = await Runner(target, EvalContext()).run([markets])
        assert [v.status for v in result.attempts[0].verdicts] == expected


def test_analytical_run_and_replay(write, tmp_path, monkeypatch, capsys):
    # R42 scenario: Private results and compatible reruns
    monkeypatch.chdir(tmp_path)
    config = write(
        "fda-cli.yaml",
        """version: 1
agents:
  sales:
    suites: suite.yaml
    environments:
      local: {workspace_id: workspace, data_agent_id: demo}
judge: {endpoint: https://judge.example.invalid/chat, model: fixture}
""",
    )
    suite = write(
        "suite.yaml",
        """version: 1
agent: sales
cases:
  - id: markets
    question: Top two regions?
    repeat: 3
    expect:
      - ranking: {column: Region, values: [SecretWest, SecretEast]}
      - set: {column: Region, values: [SecretEast, SecretWest]}
      - table_cell: {row: SecretEast, column: Sales, value: 68413.75}
  - id: change
    question: Annual change?
    severity: critical
    expect:
      - percentage_change: {from_value: 80, to_value: 60}
  - id: total
    question: Total sales?
    expect:
      - numeric_range: {min: 76190, max: 76195}
  - id: period
    question: Reporting period?
    expect:
      - date_interval: {start: 2024-02-29, end: 2024-03-31}
""",
    )
    target = FakeTarget(
        {
            "Top two regions?": [TABLE, TABLE.replace("68413.75", "99991.55"), TABLE],
            "Annual change?": "PRIVATE growth +37.89%",
            "Total sales?": "76192.50",
            "Reporting period?": "2024-02-29 to 2024-03-31",
        }
    )
    monkeypatch.setattr("fda_cli.auth.make_credential", lambda method: None)
    monkeypatch.setattr("fda_cli.targets.mcp_remote.McpRemoteTarget", lambda *a, **k: target)
    monkeypatch.setattr("fda_cli.cli._build_judge", lambda *a: pytest.fail("unexpected judge"))
    assert main(["run", "--agent", "sales", "--env", "local"]) == 1
    output = capsys.readouterr().out
    assert "3 pass" in output and "1 unstable" in output and "percentage_change" in output
    saved = RunResult.read(Path("out/results.json"))
    assert all(c.advanced and c.evaluation_hash for c in saved.cases)
    assert saved.usage.judge_calls == 0 and saved.usage.questions_asked == 6
    assert saved.gate and saved.gate.reasons == ["critical cases failing: change"]
    markets = saved.cases[0]
    assert markets.unstable and markets.status == "pass"
    [ranking, members, cell] = markets.attempts[1].verdicts
    assert ranking.details["values"] == members.details["values"] == ["SecretWest", "SecretEast"]
    assert cell.details["reason_code"] == "value_mismatch"
    assert cell.details["matched"] == 99991.55
    lines = Path("out/results.jsonl").read_text("utf8").splitlines()
    incremental = {data["id"]: data for data in map(json.loads, lines)}
    for case in saved.to_dict()["cases"]:
        assert case["attempts"] == incremental[case["id"]]["attempts"]
        for attempt in case["attempts"]:
            for index, verdict in enumerate(attempt["verdicts"]):
                assert verdict["details"]["index"] == index
                assert verdict["details"]["reason_code"] == verdict["reason"]

    config.rename("old-config.yaml")
    suite.rename("old-suite.yaml")
    for fmt, name in (("md", "report.md"), ("junit", "junit.xml")):
        assert main(["report", "out/results.json", "--format", fmt, "--out", name]) == 0
        assert Path(name).read_bytes() == (Path("out") / name).read_bytes()
        shared = Path(name).read_text("utf8") + output
        for private in (
            "SecretWest",
            "SecretEast",
            "76192",
            "99991",
            "37.89",
            "PRIVATE",
            "2024-02-29",
        ):
            assert private not in shared
    assert main(["report", "out/results.json", "--details"]) == 0
    assert "PRIVATE" in capsys.readouterr().out
    assert len(target.calls) == 6


@pytest.mark.parametrize(
    ("kind", "first", "second", "text"),
    [
        ("ranking", ["Red", "Blue"], ["Blue", "Red"], "Red, Blue"),
        ("set", ["Red", "Blue"], ["Red"], "Blue, Red"),
        (
            "table_cell",
            {"row": "SecretEast", "column": "Sales", "value": 68413.75},
            {"row": "SecretWest", "column": "Sales", "value": 68413.75},
            TABLE,
        ),
        ("numeric_range", {"min": 0, "max": 10}, {"min": 0, "max": 9}, "10"),
        ("percentage_change", {"value": 5, "abs_tol": 1}, {"value": 5, "abs_tol": 0}, "6%"),
        (
            "date_interval",
            {"start": "2025-01-01", "end": "2025-03-31"},
            {"start": "2025-01-01", "end": "2025-04-01"},
            "2025-01-01 to 2025-03-31",
        ),
    ],
)
async def test_relative_rules_require_matching_checks(make_case, kind, first, second, text):
    # R42 scenario: Private results and compatible reruns
    async def run(params, answer):
        case = make_case([{kind: params}], severity="critical")
        target = FakeTarget({case.question: answer})
        cases = await Runner(target, EvalContext()).run([case])
        return RunResult(RunMeta("sales", "local", "remote", "start"), cases)

    baseline = await run(first, text)
    current = await run(second, text)
    assert baseline.pass_rate == 1 and current.pass_rate == 0
    gate = evaluate_gate(current, baseline, GateConfig())
    assert not gate.passed and gate.reasons == ["critical cases failing: case-1"]
    assert "settings changed" in gate.warnings[0]
    assert not current.cases[0].deltas_pp and not gate.regressions
    assert evaluate_gate(current, baseline, GateConfig(fail_on_critical=False)).passed

    regression = await run(first, "")
    gate = evaluate_gate(regression, baseline, GateConfig(fail_on_critical=False))
    assert not gate.passed and gate.regressions == ["case-1"]
    assert regression.cases[0].deltas_pp["attempt_pass_rate"] == -100
