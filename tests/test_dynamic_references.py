"""End-to-end dynamic evidence, using a local target and no external services."""

import json
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from unittest.mock import Mock

import pytest

from fda_cli.assertions import EvalContext
from fda_cli.cli import main
from fda_cli.config import ConfigError
from fda_cli.fabric import rest_references, sql_reference
from fda_cli.results import RunResult
from fda_cli.runner import Runner
from fda_cli.suite.loader import load_suites
from fda_cli.targets import FakeTarget

CONFIG = """version: 1
agents:
  sales:
    suites: suite.yaml
    environments:
      local: {workspace_id: workspace, data_agent_id: demo}
      other: {workspace_id: different, data_agent_id: demo}
"""
SUITE = """version: 1
agent: sales
cases:
  - id: sales-revenue
    question: Revenue?
    tags: [revenue]
    severity: critical
    repeat: 2
    reference_query: THIS PRIVATE METADATA MUST NEVER RUN
    expect:
      - numeric:
          scope: {metric: revenue, period: "2025", unit: EUR}
          reference: {source: warehouse, selection: query}
          value: 150.25
          abs_tol: 0.01
"""
MORE = """  - id: sales-again
    question: Total revenue?
    tags: [revenue]
    expect:
      - numeric:
          scope: {metric: revenue, period: "2025", unit: EUR, locale: en-US}
          reference: {source: warehouse, selection: query}
  - id: order-count
    question: Orders?
    expect:
      - numeric:
          scope: {metric: orders}
          reference: {source: model, selection: query}
      - numeric:
          scope: {metric: orders}
          reference: {source: model, selection: latest}
"""
CATALOG = """version: 1
agent: sales
environment: local
identity: private-reader
visibility: private-region
snapshot: private-snapshot
timeout_s: 7
queries:
  warehouse:
    language: sql
    server: private-server.datawarehouse.fabric.microsoft.com
    database: Warehouse
    query: SELECT SUM(Total) FROM dbo.PrivateSales WHERE YearId = 2025
    scope: {metric: revenue, period: "2025", unit: EUR}
  model:
    language: dax
    workspace_id: 00000000-0000-0000-0000-000000000001
    dataset_id: 00000000-0000-0000-0000-000000000002
    query: EVALUATE ROW("Orders", [PrivateOrders])
    scope: {metric: orders}
  unused:
    language: kql
    server: private.z0.kusto.fabric.microsoft.com
    database: Events
    query: PrivateEvents | count
    scope: {metric: events}
"""
HISTORY = """version: 1
visibility: market
records:
  - source: model
    scope: {metric: orders}
    visibility: market
    revision: A
    approved: true
    approved_at: "2020-01-01T00:00:00Z"
    amount: "32"
"""
RUN = ["run", "--agent", "sales", "--env", "local"]
QUERIES = ["--reference-queries", "private.yaml"]


@pytest.fixture
def project(write, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    write("fda-cli.yaml", CONFIG)
    write("suite.yaml", SUITE)
    write("private.yaml", CATALOG)
    write("history.yaml", HISTORY)
    credential = Mock()
    credential.get_token.side_effect = RuntimeError("PRIVATE TOKEN AND PROVIDER ERROR")
    monkeypatch.setattr("fda_cli.auth.make_credential", lambda method: credential)
    monkeypatch.setattr(
        "fda_cli.targets.mcp_remote.McpRemoteTarget", lambda *a, **k: pytest.fail("unexpected MCP")
    )
    return credential


@pytest.mark.parametrize("command", [["validate"], RUN])
def test_offline_binding(command, project, write, monkeypatch, capsys):
    # R43 scenario: Offline binding and permissions
    monkeypatch.setattr(
        "fda_cli.auth.make_credential", lambda method: pytest.fail("unexpected auth")
    )
    assert main(command) == 2
    assert "--reference-queries" in capsys.readouterr().err
    for bad in (
        CATALOG.replace("local", "unknown"),
        CATALOG.replace("warehouse:", "unknown:"),
        CATALOG.replace("2025", "2024"),
        CATALOG.replace("PrivateEvents | count", ".clear PRIVATE"),
        CATALOG.replace("private-server.", "private-server@abc."),
        CATALOG.replace("identity:", "api_key:"),
        CATALOG.replace("version: 1", "version: 1\nversion: PRIVATE"),
    ):
        write("private.yaml", bad)
        assert main(command + QUERIES) == 2
        err = capsys.readouterr().err
        assert "PRIVATE" not in err and "private-reader" not in err
    write("private.yaml", CATALOG)
    assert main(["validate", *QUERIES]) == 0
    assert main([*RUN[:-1], "other", *QUERIES]) == 2
    write("out/results.jsonl", CATALOG)
    assert main([*RUN, "--reference-queries", "out/results.jsonl"]) == 2
    assert Path("out/results.jsonl").read_text("utf8") == CATALOG


def target_for(monkeypatch, answers):
    target = FakeTarget(answers)
    monkeypatch.setattr("fda_cli.targets.mcp_remote.McpRemoteTarget", lambda *a, **k: target)
    return target


def test_unallocated_conversation_skips_dynamic_reads(project, write, monkeypatch, tmp_path):
    # R7 scenario: Whole conversation budget
    write("fda-cli.yaml", CONFIG + "run: {max_questions: 1}\n")
    write("suite.yaml", SUITE.replace("    tags:", "    turns: [Previous]\n    tags:"))
    monkeypatch.setattr(sql_reference, "read_sql", lambda *_: pytest.fail("unexpected SQL"))
    target = FakeTarget({})
    monkeypatch.setattr("fda_cli.targets.mcp_remote.McpRemoteTarget", lambda *a, **k: target)
    assert main([*RUN, *QUERIES, "--out", "skipped"]) == 1
    result = RunResult.read(tmp_path / "skipped/results.json")
    assert result.usage.questions_asked == 0 and not target.calls
    assert result.cases[0].status == "not_run" and result.cases[0].references == {}


def test_freeze_and_report(project, write, monkeypatch, capsys):
    # R43 scenario: Read once per selected source
    # R43 scenario: Private evidence and offline replay
    write("suite.yaml", SUITE + MORE)
    reads = []

    def read(query, credential, timeout_s):
        assert credential is project and timeout_s == 7
        reads.append(query.language)
        assert "PRIVATE METADATA" not in query.query
        return Decimal("12834.50") if query.language == "sql" else Decimal(32)

    def answer(question):
        assert reads == ["sql", "dax"]
        return "Orders 32" if question == "Orders?" else "Revenue 2025 EUR 12834.50"

    monkeypatch.setattr(sql_reference, "read_sql", read)
    monkeypatch.setattr(rest_references, "read_dax", read)
    monkeypatch.setattr(rest_references, "read_kql", lambda *a: pytest.fail("unused query"))
    target = target_for(
        monkeypatch, dict.fromkeys(["Revenue?", "Total revenue?", "Orders?"], answer)
    )
    assert main([*RUN, *QUERIES, "--references", "history.yaml"]) == 0
    assert len(target.calls) == 4 and reads == ["sql", "dax"]
    saved = RunResult.read(Path("out/results.json"))
    assert saved.pass_rate == 1 and saved.usage.judge_calls == 0
    first, second, third = saved.cases
    assert first.diagnostics == ["outdated_expectation"]
    evidence = first.references["0"]
    assert evidence == second.references["0"]
    assert evidence.amount == "12834.50" and evidence.language == "sql"
    assert evidence.approved_at is None and len(evidence.query_hash) == 64
    assert datetime.fromisoformat(evidence.observed_at).tzinfo is not None
    assert third.references["0"].language == "dax"
    assert third.references["1"].revision == "A"
    stream = Path("out/results.jsonl").read_text("utf8")
    incremental = {item["id"]: item for item in map(json.loads, stream.splitlines())}
    for case in saved.to_dict()["cases"]:
        assert case["references"] == incremental[case["id"]]["references"]
    for file in ("private.yaml", "history.yaml", "suite.yaml", "fda-cli.yaml"):
        Path(file).rename(file + ".old")
    terminal = capsys.readouterr()
    for fmt, name in (("md", "report.md"), ("junit", "junit.xml")):
        assert main(["report", "out/results.json", "--format", fmt, "--out", name]) == 0
        assert Path(name).read_bytes() == (Path("out") / name).read_bytes()
        shared = Path(name).read_text("utf8") + terminal.out + terminal.err
        for value in ("12834", "private-", "warehouse", evidence.query_hash):
            assert value not in shared
        all_files = shared + stream + Path("out/results.json").read_text("utf8")
        for private in ("PrivateSales", "PrivateOrders", "PRIVATE", "private-server"):
            assert private not in all_files
    assert reads == ["sql", "dax"]


@pytest.mark.parametrize("limit", [True, False])
def test_query_budget_and_filter(project, write, monkeypatch, limit):
    # R43 scenario: Read once per selected source
    write("suite.yaml", SUITE + MORE)
    if limit:
        write("fda-cli.yaml", CONFIG + "run: {max_questions: 2}\n")
    read = Mock(return_value=Decimal("150.25"))
    monkeypatch.setattr(sql_reference, "read_sql", read)
    monkeypatch.setattr(rest_references, "read_dax", lambda *a: pytest.fail("unselected"))
    target_for(
        monkeypatch, dict.fromkeys(["Revenue?", "Total revenue?"], "Revenue 2025 EUR 150.25")
    )
    args = [] if limit else ["--tags", "revenue"]
    assert main([*RUN, *QUERIES, *args]) == (1 if limit else 0)
    read.assert_called_once()
    saved = RunResult.read(Path("out/results.json"))
    assert saved.usage.questions_asked == (2 if limit else 3)
    assert saved.count("not_run") == (2 if limit else 0)
    assert all(not c.references for c in saved.cases if c.status == "not_run")


def test_reference_failure_stops_run(project, write, monkeypatch, capsys):
    # R43 scenario: Failed reference read
    write("suite.yaml", SUITE + MORE)
    write("out/results.jsonl", "previous")
    monkeypatch.setattr(sql_reference, "read_sql", lambda *a: Decimal("150.25"))
    assert main([*RUN, *QUERIES, "--references", "history.yaml"]) == 3
    project.get_token.assert_called_once()
    err = capsys.readouterr().err
    assert "DAX" in err and "PRIVATE" not in err and "150.25" not in err
    assert Path("out/results.jsonl").read_text("utf8") == "previous"
    assert not Path("out/results.json").exists()


async def test_history_cannot_supply_a_query(project):
    # R43 scenario: Explicit opt-in
    cases = load_suites([Path("suite.yaml")]).cases
    target = FakeTarget({})
    with pytest.raises(ConfigError, match="missing dynamic reference"):
        await Runner(target, EvalContext()).run(cases)
    assert not target.calls


@pytest.mark.parametrize(
    ("amount", "answer", "tolerance", "status"),
    [
        ("9007199254740993", "9007199254740992", "0", "fail"),
        ("9007199254740993", "9007199254740993", "0", "pass"),
        ("150.26", "150.25", "0.01", "pass"),
        ("150.260001", "150.25", "0.01", "fail"),
        ("150.25", "-EUR 150.25", "0", "fail"),
    ],
)
def test_query_tolerance(project, write, monkeypatch, amount, answer, tolerance, status):
    # R43 scenario: Read once per selected source
    write("suite.yaml", SUITE.replace("abs_tol: 0.01", "abs_tol: " + tolerance))
    monkeypatch.setattr(sql_reference, "read_sql", lambda *a: Decimal(amount))
    text = answer if "EUR" in answer else "EUR " + answer
    target_for(monkeypatch, {"Revenue?": "Revenue 2025 " + text})
    assert main([*RUN, *QUERIES]) == (0 if status == "pass" else 1)
    [case] = RunResult.read(Path("out/results.json")).cases
    assert case.status == status
    if "9007" in answer:
        assert str(case.attempts[0].verdicts[0].details["matched"]).split(".")[0] == answer


@pytest.mark.parametrize(
    ("edit", "amount", "label"),
    [
        (None, "150.250", "agent_regression"),
        (None, "170.25", "data_change"),
        (("private-snapshot", "snapshot-b"), "170.25", "data_change"),
        (("private-snapshot", "snapshot-b"), "150.25", None),
        (("snapshot: private-snapshot", ""), "150.25", None),
        (("private-reader", "other-reader"), "170.25", None),
        (("private-region", "other-region"), "170.25", None),
        (("SUM(Total)", "SUM(OtherTotal)"), "170.25", None),
        (("private-server.", "other-server."), "170.25", None),
        (("database: Warehouse", "database: Different"), "150.25", None),
    ],
)
def test_snapshot_comparison(project, write, monkeypatch, edit, amount, label):
    # R43 scenario: Comparable snapshots
    read = Mock(side_effect=[Decimal("150.25"), Decimal(amount)])
    monkeypatch.setattr(sql_reference, "read_sql", read)
    target_for(monkeypatch, {"Revenue?": "Revenue 2025 EUR 150.25"})
    assert main([*RUN, *QUERIES, "--out", "original"]) == 0
    baseline = Path("original/results.json")
    before = baseline.read_bytes()
    if edit:
        write("private.yaml", CATALOG.replace(*edit))
    target_for(monkeypatch, {"Revenue?": "Revenue 2025 EUR 100"})
    assert main([*RUN, *QUERIES, "--baseline", str(baseline)]) == 1
    assert read.call_count == 2 and baseline.read_bytes() == before
    result = RunResult.read(Path("out/results.json"))
    [case] = result.cases
    assert case.status == "fail" and "critical cases failing" in result.gate.reasons[0]
    assert set(case.diagnostics) - {"outdated_expectation"} == ({label} if label else set())
    if label == "agent_regression":
        assert result.gate.regressions == [case.id] and result.gate.compared_cases == 1
        assert case.deltas_pp["attempt_pass_rate"] == -100
    else:
        assert case.baseline_status == "excluded"
        assert not result.gate.regressions and not case.deltas_pp
        assert result.gate.compared_cases == 0


def test_packaged_dynamic_example(tmp_path, monkeypatch):
    # R43 scenario: Read once per selected source
    example = Path(__file__).resolve().parents[1] / "examples" / "dynamic"
    monkeypatch.chdir(tmp_path)
    options = [
        "--config",
        str(example / "fda-cli.yaml"),
        "--reference-queries",
        str(example / "queries.yaml"),
    ]
    assert main(["validate", *options]) == 0
    monkeypatch.setenv("FDA_CLI_WORKSPACE_ID", "workspace")
    monkeypatch.setenv("FDA_CLI_SALES_AGENT_ID", "demo")
    monkeypatch.setattr("fda_cli.auth.make_credential", lambda method: None)
    calls = []

    def read(query, credential, timeout_s):
        calls.append(query.language)
        return Decimal({"sql": "720.50", "dax": "87", "kql": "193"}[query.language])

    monkeypatch.setattr(sql_reference, "read_sql", read)
    monkeypatch.setattr(rest_references, "read_dax", read)
    monkeypatch.setattr(rest_references, "read_kql", read)
    cases = load_suites([example / "suite.yaml"]).cases
    answers = ["Revenue in 2025 was EUR 720.50.", "Spain had 87 orders.", "193 checkout events."]
    target_for(monkeypatch, {c.question: a for c, a in zip(cases, answers, strict=True)})
    assert main([*RUN, *options]) == 0
    assert calls == ["sql", "dax", "kql"]
    result = RunResult.read(Path("out/results.json"))
    assert result.pass_rate == 1 and result.usage.questions_asked == 4
    assert [c.references["0"].language for c in result.cases] == calls
