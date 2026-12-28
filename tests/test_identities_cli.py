"""Comparison decisions and failures through the public CLI with no live access."""

import json
import xml.etree.ElementTree as ET
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from fda_cli.baseline import access_baseline_file
from fda_cli.cli import main
from fda_cli.fabric.reference_base import ReferenceFailure
from fda_cli.identity_auth import IdentityAuthError
from fda_cli.results import RunResult
from fda_cli.targets import FakeTarget
from fda_cli.targets.base import TargetError

CONFIG = """version: 1
agents:
  private-agent:
    suites: private.yaml
    environments:
      lab: {workspace_id: workspace, data_agent_id: demo}
run: {concurrency: 1, max_questions: 6}
report: {comment_details: true}
"""
SUITE = """version: 1
agent: private-agent
cases:
  - id: visible
    question: Private count?
    repeat: 3
    reference_query: NEVER EXECUTE
    expect:
      - numeric: {value: 91379, abs_tol: 1}
      - not_contains: [PROTECTED]
"""
PLAN = """version: 1
environment: lab
snapshot: private-snapshot
cases: [visible]
profiles:
  private-first:
    agent: private-agent
    visibility: private-full
    visible_rows: 67891
    auth: {method: cli, config_dir_env: PRIVATE_A}
  private-second:
    agent: private-agent
    visibility: private-limited
    visible_rows: 0
    auth: {method: cli, config_dir_env: PRIVATE_B}
control:
  language: sql
  server: private.datawarehouse.fabric.microsoft.com
  database: Private
  scope: {metric: orders}
  query: SELECT COUNT(*) FROM PrivateOrders
"""
RUN = ["identities", "run", "plan.yaml", "--out", "run"]
SAVED = Path("run/comparison.json")
REPORT = ["identities", "report", str(SAVED)]


@pytest.fixture
def setup(tmp_path, monkeypatch, write):
    monkeypatch.chdir(tmp_path)
    write("fda-cli.yaml", CONFIG)
    write("private.yaml", SUITE)
    write("plan.yaml", PLAN)
    read = Mock(side_effect=[Decimal("67891"), Decimal("0")])
    monkeypatch.setattr("fda_cli.fabric.sql_reference.read_sql", read)
    bound = {
        key: SimpleNamespace(credential=object(), principal_hash=str(i) * 64, close=Mock())
        for i, key in enumerate(("private-first", "private-second"))
    }
    resolve = Mock(return_value=bound)
    monkeypatch.setattr("fda_cli.identity_auth.resolve_credentials", resolve)
    monkeypatch.setattr("fda_cli.auth.make_credential", lambda *_: pytest.fail("ambient login"))
    monkeypatch.setattr("fda_cli.cli._build_judge", lambda *_: pytest.fail("unexpected judge"))
    answers = ["91379", "91379"]

    def open_session(url, credential, **kwargs):
        i = [c.credential for c in bound.values()].index(credential)
        return FakeTarget({"Private count?": answers[i]})

    sessions = Mock(side_effect=open_session)
    monkeypatch.setattr("fda_cli.targets.mcp_remote.McpRemoteTarget", sessions)
    return SimpleNamespace(
        resolve=resolve, read=read, bound=bound, sessions=sessions, answers=answers
    )


@pytest.mark.parametrize(
    ("read", "code", "reason"),
    [
        (Decimal(99), 1, "control_mismatch"),
        (Decimal(-1), 3, "control_error"),
        (Decimal("0.5"), 3, "control_error"),
        (None, 3, "control_error"),
        (ReferenceFailure("PRIVATE provider denied"), 3, "control_error"),
    ],
)
def test_source_failure_stops_all_questions(setup, read, code, reason, capsys):
    # R45 scenario: Unfiltered source controls
    setup.read.side_effect = [Decimal(67891), read]
    assert main(RUN) == code
    setup.sessions.assert_not_called()
    report = json.loads(SAVED.read_bytes())
    assert report["decision"] == reason and report["asked"] == 0
    assert report["profiles"][0]["control"] == "match"
    assert report["profiles"][1]["control"] == ("mismatch" if code == 1 else "error")
    assert not Path("run/profile-1").exists()
    for bound in setup.bound.values():
        bound.close.assert_called_once()
    output = capsys.readouterr()
    assert "PRIVATE" not in output.out + output.err + SAVED.read_text("utf8")
    xml = ET.parse("run/junit.xml").getroot()
    assert xml.get("errors" if code == 3 else "failures") == "1"


def test_preflight_guards(setup, write, capsys):
    # R45 scenario: Independent credentials and renewal
    # R45 scenario: Equivalent questions and strict evidence
    # R45 scenario: Safe comparison and replay
    write("fda-cli.yaml", CONFIG.replace("max_questions: 6", "max_questions: 5"))
    assert main(RUN) == 1
    assert json.loads(SAVED.read_bytes())["decision"] == "insufficient_budget"
    before = SAVED.read_bytes()
    assert main(RUN) == 2 and SAVED.read_bytes() == before
    assert main([*REPORT, "--out", str(SAVED)]) == 2 and SAVED.read_bytes() == before
    setup.resolve.assert_not_called()
    write("fda-cli.yaml", CONFIG)
    setup.resolve.side_effect = IdentityAuthError("PRIVATE token error")
    assert main([*RUN[:-1], "auth"]) == 3
    setup.read.assert_not_called()
    setup.sessions.assert_not_called()
    output = capsys.readouterr()
    assert "PRIVATE" not in output.out + output.err


@pytest.mark.parametrize("fatal", [True, False])
def test_denial_never_counts_as_restricted_success(setup, fatal, capsys):
    # R45 scenario: Equivalent questions and strict evidence
    setup.answers[1] = TargetError("PRIVATE provider message", fatal=fatal)
    assert main(RUN) == 3
    saved = json.loads(SAVED.read_bytes())
    assert saved["asked"] == (4 if fatal else 6)
    assert saved["profiles"][1]["cases"] == {"visible": "target_error"}
    assert Path("run/profile-2/results.jsonl").is_file()
    output = capsys.readouterr()
    assert "PRIVATE provider" not in output.out + output.err
    assert all(
        "PRIVATE provider" not in p.read_text("utf8") for p in Path("run").rglob("*") if p.is_file()
    )


@pytest.mark.parametrize(
    ("answer", "code", "outcome"),
    [
        ("91379", 0, "pass"),
        ("91380", 1, "pass"),
        (["91379", "91379 PROTECTED", "91379"], 1, "forbidden_content"),
        (["91379", "91380", "91379"], 1, "unstable_value"),
    ],
)
def test_private_replay_and_strict_decision(setup, answer, code, outcome, capsys):
    # R45 scenario: Expected and unexpected differences
    # R45 scenario: Equivalent questions and strict evidence
    # R45 scenario: Safe comparison and replay
    setup.answers[1] = answer
    assert main(RUN) == code
    saved = json.loads(SAVED.read_bytes())
    assert saved["profiles"][1]["cases"] == {"visible": outcome}
    assert saved["profiles"][1]["observed_rows"] == 0
    if answer == "91380":
        assert saved["pairs"][0]["relation"] == "unexpected_difference"
        assert all(p["gate_passed"] for p in saved["profiles"])
    for path in ("plan.yaml", "private.yaml", "fda-cli.yaml"):
        Path(path).rename("old-" + path)
    for fmt, name in (("md", "report.md"), ("junit", "junit.xml")):
        assert main([*REPORT, "--out", name, "--format", fmt]) == 0
        assert Path(name).read_bytes() == (Path("run") / name).read_bytes()
        assert main(["report", "run/profile-1/results.json", "--format", fmt]) == 0
    assert setup.resolve.call_count == 1 and setup.read.call_count == setup.sessions.call_count == 2
    output = capsys.readouterr()
    shared = (
        output.out
        + output.err
        + Path("report.md").read_text("utf8")
        + Path("junit.xml").read_text("utf8")
    )
    for text in ("91379", "91380", "67891", "private", "protected", "select count"):
        assert text not in shared.lower()


def test_automatic_baseline_selection(setup):
    # R45 scenario: Isolated identity baselines
    # R46 scenario: Comparable performance
    assert main(RUN) == 0
    results = Path("run/profile-1/results.json")
    assert main(["baseline", "update", "--from", str(results)]) == 0
    selected = access_baseline_file(Path(".fda-cli/baselines"), RunResult.read(results).meta)
    assert selected.is_file()
    setup.read.side_effect = [Decimal(67891), Decimal(0)]
    setup.answers[0] = "91000"
    assert main([*RUN[:-1], "again"]) == 1
    first, second = [RunResult.read(Path(f"again/profile-{i}/results.json")) for i in (1, 2)]
    assert first.gate.regressions == ["visible"]
    assert first.meta.target_hash == first.meta.access.target_hash
    assert first.gate.latency["compared_cases"] == 1
    assert second.gate.latency is None
    assert second.cases[0].baseline_status == "new"
    assert (
        main(["run", "--agent", "private-agent", "--env", "lab", "--baseline", str(selected)]) == 2
    )
    selected.write_bytes(Path("run/profile-2/results.json").read_bytes())
    setup.read.side_effect = [Decimal(67891), Decimal(0)]
    assert main([*RUN[:-1], "foreign"]) == 2
    assert setup.sessions.call_count == 4
