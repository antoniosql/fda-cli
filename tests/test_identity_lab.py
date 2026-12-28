"""Exercise the checked-in access comparison with isolated, in-memory SQL views."""

import csv
import json
import sqlite3
import xml.etree.ElementTree as ET
from contextlib import ExitStack, closing
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from fda_cli.cli import main
from fda_cli.identity_comparison import Comparison
from fda_cli.identity_plan import load_plan
from fda_cli.results import RunResult
from fda_cli.suite.loader import load_suites
from fda_cli.targets import FakeTarget

LAB = Path(__file__).parent / "live"
PLAN = LAB / "identities.yaml"


@pytest.fixture
def sources():
    with (LAB / "fda_orders.csv").open(encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream))
    with ExitStack() as stack:
        views = []
        for restriction in ("", " WHERE market = 'Spain'"):
            db = stack.enter_context(closing(sqlite3.connect(":memory:")))
            db.execute("CREATE TABLE snapshot (order_date TEXT, market TEXT, amount_eur NUMERIC)")
            db.executemany("INSERT INTO snapshot VALUES (:order_date, :market, :amount_eur)", rows)
            db.execute("CREATE VIEW fda_orders AS SELECT * FROM snapshot" + restriction)
            db.execute("PRAGMA query_only=ON")
            views.append(db)
        yield views


def _answers(db, cases):
    # Only this test builds simulated agent answers from the lab's local SQL examples.
    answers = {}
    for case in cases:
        [(amount,)] = db.execute(case.reference_query).fetchall()
        scope = case.expect[0].numeric.scope
        if scope:
            labels = " ".join([scope.metric, scope.period, *(scope.filters or [])])
            answers[case.question] = f"{labels} {amount:.2f} {scope.unit}"
        else:
            answers[case.question] = str(amount)
    return answers


@pytest.mark.parametrize("leak", [False, True])
def test_frozen_identity_lab(sources, write, tmp_path, monkeypatch, capsys, leak):
    # R45 scenario: Offline identity plan
    # R45 scenario: Unfiltered source controls
    # R45 scenario: Equivalent questions and strict evidence
    # R45 scenario: Expected and unexpected differences
    # R45 scenario: Safe comparison and replay
    monkeypatch.setenv("FDA_CLI_WORKSPACE_ID", "test-workspace")
    monkeypatch.setenv("FDA_CLI_SALES_AGENT_ID", "test-agent")
    # Isolate the checked-in suites from any local lab baselines.
    config = write("fda-cli.yaml", (LAB / "fda-cli.yaml").read_text("utf8"))
    for folder in ("core", "restricted"):
        path = f"{folder}/orders.yaml"
        write(path, (LAB / path).read_text("utf8"))
    plan = load_plan(PLAN)
    cases = load_suites([LAB / "core"], tags=["access"]).cases
    assert [c.id for c in cases] == plan.cases
    answers = [_answers(db, cases) for db in sources]
    france = next(c.question for c in cases if c.id == "france-orders")
    assert [a[france] for a in answers] == ["5", "0"]
    if leak:
        # The source correctly filters the rows, but the agent returns the unrestricted count.
        answers[1][france] = answers[0][france]

    credentials = [object(), object()]
    bound = {
        key: SimpleNamespace(
            credential=credentials[i], principal_hash=str(i + 1) * 64, close=Mock()
        )
        for i, key in enumerate(("reader-all", "reader-spain"))
    }
    resolve = Mock(return_value=bound)
    calls = []
    targets = []

    def control(query, credential, timeout_s):
        assert query.query == "SELECT COUNT(*) FROM fda_orders"
        i = credentials.index(credential)
        calls.append(("sql", i))
        [(count,)] = sources[i].execute(query.query).fetchall()
        return Decimal(count)

    def open_session(endpoint, credential, **kwargs):
        assert endpoint.endswith("/workspaces/test-workspace/dataagents/test-agent/agent")
        i = credentials.index(credential)
        calls.append(("mcp", i))
        targets.append(FakeTarget(answers[i]))
        return targets[-1]

    monkeypatch.setattr("fda_cli.identity_auth.resolve_credentials", resolve)
    monkeypatch.setattr("fda_cli.fabric.sql_reference.read_sql", control)
    monkeypatch.setattr("fda_cli.targets.mcp_remote.McpRemoteTarget", open_session)
    args = [str(PLAN), "--config", str(config)]
    assert main(["identities", "validate", *args]) == 0
    resolve.assert_not_called()
    assert not calls
    out = tmp_path / "out"
    assert main(["identities", "run", *args, "--out", str(out)]) == int(leak)
    resolve.assert_called_once_with(plan)
    assert calls == [("sql", 0), ("sql", 1), ("mcp", 0), ("mcp", 1)]
    assert [len(t.calls) for t in targets] == [10, 4]
    for t in targets:
        assert list(dict.fromkeys(t.calls)) == [c.question for c in cases]
    for i, (key, principal) in enumerate(bound.items(), 1):
        principal.close.assert_called_once()
        directory = out / f"profile-{i}"
        run = RunResult.read(directory / "results.json")
        assert run.meta.access.profile == key
        assert run.meta.access.principal_hash == principal.principal_hash
        assert run.meta.access.observed_rows == plan.profiles[key].visible_rows
        assert [c.id for c in run.cases] == plan.cases
        assert run.usage.judge_calls == 0
        lines = (directory / "results.jsonl").read_text("utf8").splitlines()
        assert len(lines) == 4
        assert {json.loads(line)["id"] for line in lines} == set(plan.cases)

    comparison = Comparison.model_validate_json((out / "comparison.json").read_bytes())
    assert comparison.asked == comparison.planned == 14
    assert comparison.decision == ("failed" if leak else "passed")
    assert [p.control for p in comparison.profiles] == ["match", "match"]
    assert len(comparison.pairs) == 4
    assert {pair.case: pair.relation for pair in comparison.pairs} == {
        "visible-orders": "expected_difference",
        "revenue-2025": "expected_difference",
        "spain-2025": "expected_same",
        "france-orders": "unexpected_same" if leak else "expected_difference",
    }
    markdown = (out / "report.md").read_text("utf8")
    xml = (out / "junit.xml").read_text("utf8")
    assert "spain-2025" in markdown and "france-orders" in xml
    assert ("same value where a difference was expected" in markdown) == leak
    assert bool(ET.fromstring(xml).findall("testcase/failure")) == leak
    terminal = capsys.readouterr()
    shared = terminal.out + terminal.err + markdown + xml
    for private in (*bound, "spain-only", "all-markets", "fda_orders", "1060", "720.50", france):
        assert private not in shared
