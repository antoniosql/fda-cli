"""R11 through run, baseline update and offline report, with scripted SQL."""

import json
from pathlib import Path

import pytest

from fda_cli.cli import main
from fda_cli.targets import FakeTarget

_CONFIG = """version: 1
agents:
  sales:
    suites: cases
    environments:
      local: {workspace_id: workspace, data_agent_id: demo}
run: {concurrency: 1, max_questions: 3}
gate:
  max_new_failures: null
  max_drop_pp: 75
"""
_SUITE = """version: 1
agent: sales
cases:
  - id: orders
    question: Orders?
    repeat: 2
    expect:
      - numeric: 19
      - query_contains: PRIVATE_orders
      - query_not_contains: PRIVATE_archive
  - id: returns
    question: Returns?
    expect:
      - numeric: 3
      - query_not_contains: PRIVATE_excluded
"""
_QUERIES = {
    "Orders?": "SELECT COUNT(*) FROM PRIVATE_orders",
    "Returns?": "SELECT COUNT(*) FROM PRIVATE_returns",
}
_CHANGED = "SELECT COUNT(*) FROM PRIVATE_orders JOIN PRIVATE_archive USING (PRIVATE_key)"


@pytest.fixture
def run_queries(write, monkeypatch, tmp_path, capsys):
    monkeypatch.chdir(tmp_path)
    write("fda-cli.yaml", _CONFIG)
    write("cases/sales.yaml", _SUITE)
    monkeypatch.setattr("fda_cli.auth.make_credential", lambda *_: object())

    def run(folder, queries, exit_code):
        target = FakeTarget({"Orders?": "19", "Returns?": "3"}, queries=queries)
        monkeypatch.setattr("fda_cli.targets.mcp_remote.McpRemoteTarget", lambda *a, **k: target)
        args = ["run", "--agent", "sales", "--env", "local", "--out", folder, "--details"]
        assert main(args) == exit_code
        captured = capsys.readouterr()
        assert "PRIVATE" not in captured.out + captured.err
        for name in ("results.json", "results.jsonl", "report.md", "junit.xml"):
            assert "PRIVATE" not in (Path(folder) / name).read_text("utf8")
        data = json.loads((Path(folder) / "results.json").read_text("utf8"))
        assert data["usage"]["questions_asked"] == len(target.calls) == 3
        return data, captured.out

    run("initial", _QUERIES, 0)
    assert main(["baseline", "update", "--from", "initial/results.json"]) == 0
    capsys.readouterr()
    return run


def test_generated_sql_alone_trips_relative_threshold(run_queries):
    # R11 scenario: Comparable query evidence
    # Excluding the missing query changes the drop from 50 pp to 100 pp.
    data, output = run_queries("current", {"Orders?": _CHANGED}, 1)
    orders, returns = data["cases"]
    assert orders["baseline_status"] == "regression"
    assert orders["deltas_pp"]["attempt_pass_rate"] == -100
    assert returns["status"] == "pass" and returns["baseline_status"] == "excluded"
    gate = data["gate"]
    assert gate["regressions"] == ["orders"]
    assert gate["compared_cases"] == gate["latency"]["compared_cases"] == 1
    assert "pass rate dropped 100.0 pp" in output and "returns excluded" in output
    assert "Failed checks: query_not_contains" in output
    assert data["metrics"]["query_checks"] == {
        "evaluated": 4,
        "passed": 2,
        "failed": 2,
        "skipped": 1,
    }


@pytest.mark.parametrize("legacy", [False, True])
def test_incomplete_saved_evidence_excludes_only_affected_pair(run_queries, legacy):
    # R11 scenario: Comparable query evidence
    path = Path(".fda-cli/baselines/sales.json")
    saved = json.loads(path.read_text("utf8"))
    orders = saved["cases"][0]
    if legacy:
        del orders["query_checks"]
        orders["attempts"][0]["verdicts"][-1]["reason"] = "PRIVATE legacy SQL"
    else:
        # Leave the successful cached metrics intact but remove one repeated check.
        orders["attempts"][1]["verdicts"].pop()
    path.write_text(json.dumps(saved), "utf8")
    data, output = run_queries("current", {**_QUERIES, "Orders?": _CHANGED}, 0)
    orders, returns = data["cases"]
    assert orders["status"] == "fail" and orders["baseline_status"] == "excluded"
    assert not orders["deltas_pp"] and orders["latency_regression_pct"] is None
    assert returns["baseline_status"] == "still_passing"
    gate = data["gate"]
    assert not gate["regressions"] and gate["pass_rate"] == gate["baseline_pass_rate"] == 1
    assert gate["compared_cases"] == gate["latency"]["compared_cases"] == 1
    assert "orders excluded" in output


def test_missing_query_changes_gate_only_when_required_and_replays_offline(run_queries, write):
    # R11 scenario: Optional coverage rule
    # R11 scenario: Private coverage and replay
    queries = {"Orders?": _QUERIES["Orders?"]}
    default, output = run_queries("default", queries, 0)
    assert "Query checks skipped for returns" in output
    write("fda-cli.yaml", _CONFIG + "  fail_on_missing_query: true\n")
    strict, output = run_queries("strict", queries, 1)
    assert strict["cases"] == default["cases"]
    assert strict["gate"]["reasons"] == ["missing generated query evidence: returns"]
    assert "thresholds FAILED" in output
    assert "Query checks · 4 evaluated · 4 passed · 0 failed · 1 skipped" in output

    write("fda-cli.yaml", _CONFIG)
    for fmt, name in (("md", "report.md"), ("junit", "junit.xml")):
        args = ["report", "strict/results.json", "--format", fmt, "--details", "--out", name]
        assert main(args) == 0
        assert Path(name).read_bytes() == (Path("strict") / name).read_bytes()
