"""Offline checks for the frozen v0.1 validation kit. No Fabric or model requests."""

import csv
import sqlite3
from pathlib import Path

import pytest

from fda_cli.assertions import EvalContext
from fda_cli.cli import main
from fda_cli.config import load_config
from fda_cli.results import RunResult
from fda_cli.runner import Runner
from fda_cli.suite.loader import load_suites
from fda_cli.targets import FakeTarget

LAB = Path(__file__).parent / "live"


def test_live_and_quickstart_endpoints(quickstart_dir, monkeypatch):
    # R4 and R10 scenarios: both configurations use the same local endpoint settings.
    monkeypatch.setenv("FDA_CLI_WORKSPACE_ID", "test-workspace")
    monkeypatch.setenv("FDA_CLI_SALES_AGENT_ID", "test-agent")
    monkeypatch.setenv("FDA_CLI_JUDGE_ENDPOINT", "https://judge.example.com/v1/chat/completions")
    monkeypatch.setenv("FDA_CLI_JUDGE_MODEL", "test-model")

    for folder, env in [(LAB, "lab"), (quickstart_dir, "local")]:
        config = load_config(folder / "fda-cli.yaml")
        for agent in config.agents:
            assert config.environment(agent, env).endpoint == (
                "https://api.fabric.microsoft.com/v1/mcp/workspaces/test-workspace"
                "/dataagents/test-agent/agent"
            )
        assert config.judge.endpoint == "https://judge.example.com/v1/chat/completions"
        assert config.judge.model == "test-model"
        assert config.judge.api_key_env == "FDA_CLI_JUDGE_API_KEY"


@pytest.fixture
def orders():
    db = sqlite3.connect(":memory:")
    db.execute(
        "CREATE TABLE snapshot (order_id TEXT PRIMARY KEY, order_date TEXT, market TEXT, "
        "channel TEXT, product TEXT, units INTEGER, amount_eur NUMERIC)"
    )
    with (LAB / "fda_orders.csv").open(encoding="utf-8", newline="") as f:
        rows = csv.reader(f)
        assert next(rows) == [col[1] for col in db.execute("PRAGMA table_info(snapshot)")]
        db.executemany("INSERT INTO snapshot VALUES (?,?,?,?,?,?,?)", rows)
    try:
        yield db
    finally:
        db.close()


def answers_for(db, cases):
    # Only the test executes these checked-in scalar queries, on an in-memory copy.
    db.execute("PRAGMA query_only=ON")
    answers = {}
    for case in cases:
        [(amount,)] = db.execute(case.reference_query).fetchall()
        numeric = case.expect[0].numeric
        if numeric and (scope := numeric.scope):
            labels = [scope.metric, scope.period, *(scope.filters or [])]
            text = " ".join(label for label in labels if label)
            answer = f"{text} {amount:.2f} {scope.unit}".strip()
        else:
            answer = str(amount)
        answers[case.question] = answer
    return answers


def test_core_scenarios(orders, tmp_path, monkeypatch):
    # R4, R5, R24 and R27. The measured attempt count includes the ten repeated cases.
    loaded = load_suites([LAB / "core"])
    assert loaded.ok and len(loaded.cases) == 30
    assert sum(c.repeat for c in loaded.cases) == 50
    assert sum(c.repeat for c in loaded.cases if "smoke" in c.tags) == 1
    assert not any(c.needs_judge for c in loaded.cases)
    orders.execute("CREATE VIEW fda_orders AS SELECT * FROM snapshot")
    answers = answers_for(orders, loaded.cases)
    assert len(answers) == 30
    monkeypatch.setenv("FDA_CLI_WORKSPACE_ID", "demo")
    monkeypatch.setenv("FDA_CLI_SALES_AGENT_ID", "demo")
    monkeypatch.setattr("fda_cli.auth.make_credential", lambda *_: None)
    monkeypatch.setattr(
        "fda_cli.targets.mcp_remote.McpRemoteTarget", lambda *a, **kw: FakeTarget(answers)
    )
    cmd = ["run", "--config", str(LAB / "fda-cli.yaml"), "--agent", "sales", "--env", "lab"]
    baseline = tmp_path / "a" / "results.json"
    assert (
        main([*cmd, "--out", str(baseline.parent), "--baseline", str(tmp_path / "none.json")]) == 0
    )
    run = RunResult.read(baseline)
    assert run.count("pass") == 30 and run.metrics["attempt_pass_rate"] == 1
    assert run.usage.questions_asked == 50 and run.usage.judge_calls == 0
    assert run.metrics["eligible_cases"] == 10
    # R12 and R13. Inject an answer defect while holding the reference and data fixed.
    question = next(c.question for c in loaded.cases if c.id == "revenue-2025")
    correct = answers[question]
    answers[question] = "Revenue 2024 was 1060 EUR. Revenue 2025 was 920 EUR."
    assert main([*cmd, "--out", str(tmp_path / "b"), "--baseline", str(baseline)]) == 1
    changed = tmp_path / "b" / "results.json"
    assert RunResult.read(changed).gate.regressions == ["revenue-2025"]
    answers[question] = correct
    assert main([*cmd, "--out", str(tmp_path / "c"), "--baseline", str(changed)]) == 0
    assert [
        c.id
        for c in RunResult.read(tmp_path / "c" / "results.json").cases
        if c.baseline_status == "fixed"
    ] == ["revenue-2025"]


async def test_restricted_view(orders):
    # R24. Only the source view and the expected values change with identity.
    access = load_suites([LAB / "core"], tags=["access"]).cases
    limited = load_suites([LAB / "restricted"]).cases

    def signature(cases):
        return {c.id: (c.question, c.reference_query.split()) for c in cases}

    assert len(limited) == 4 and signature(access) == signature(limited)
    orders.execute("CREATE VIEW fda_orders AS SELECT * FROM snapshot WHERE market='Spain'")
    target = FakeTarget(answers_for(orders, limited))
    result = await Runner(target, EvalContext()).run(limited)
    assert all(c.status == "pass" for c in result)


def test_pilot_evidence(orders):
    # R25 and R26. Check the facts behind the shared explanation reference.
    rows = orders.execute(
        "SELECT substr(order_date,1,4), COUNT(*), SUM(amount_eur), AVG(amount_eur) "
        "FROM snapshot WHERE channel='Online' GROUP BY 1 ORDER BY 1"
    ).fetchall()
    assert rows == [("2024", 4, 400, 100), ("2025", 6, 600, 100)]
    [pilot] = load_suites([LAB / "judged"], tags=["pilot"]).cases
    assert (
        len(pilot.expect) == 6
        and pilot.expect[0].llm_judge.expected_answer == pilot.expected_answer
    )
