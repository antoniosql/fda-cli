"""Reproduce the synthetic R41 exercise offline, including draft approval and timing."""

import json
import shutil
from pathlib import Path
from types import SimpleNamespace

import pytest
from ruamel.yaml import YAML

from fda_cli import benchmark_timer
from fda_cli.cli import main
from fda_cli.suite.loader import load_suites

EXAMPLE = Path(__file__).resolve().parents[1] / "examples/benchmark/pilot"


@pytest.fixture
def plan(tmp_path, monkeypatch):
    def offline(*args, **kwargs):
        pytest.fail("benchmark pilot must stay offline")

    monkeypatch.setattr("fda_cli.auth.make_credential", offline)
    monkeypatch.setattr("fda_cli.targets.mcp_remote.McpRemoteTarget", offline)
    monkeypatch.setattr("fda_cli.cli._build_judge", offline)
    monkeypatch.setattr("fda_cli.judges.paraphrase.paraphrase", offline)
    monkeypatch.chdir(tmp_path)
    shutil.copytree(EXAMPLE, "PRIVATE")
    return Path("PRIVATE/pilot.yaml")


def _pilot(plan, dest="reports"):
    return main(["benchmark", "pilot", str(plan), "--out", dest])


def _results(dest="reports"):
    return json.loads((Path(dest) / "pilot.json").read_text("utf8"))


def test_synthetic_pilot_from_new_drafts(plan, capsys, write):
    # R41 scenario: Offline pilot report
    # R41 scenario: Export a reviewed benchmark
    baseline = write(".fda-cli/baselines/sales.json", "untouched")
    folder = plan.parent
    for quarter, group in (("q1", "a"), ("q2", "b")):
        draft = f"draft-{group}.yaml"
        material = str(folder / "draft-material.yaml")
        assert main(["benchmark", "draft", material, "--out", draft]) == 0
        for key in ("revenue", "revenue-alt", "orders", "orders-alt"):
            decision = "--reject" if key == "orders-alt" else "--approve"
            assert main(["benchmark", "review", draft, decision, f"{quarter}-{key}"]) == 0
        suite = folder / f"exported-{group}.yaml"
        assert main(["benchmark", "export", draft, "--out", str(suite)]) == 0
        assert main(["validate", str(suite)]) == 0
        expected = load_suites([folder / f"assisted-{group}.yaml"])
        loaded = load_suites([suite])
        assert expected.ok and loaded.ok and len(loaded.cases) == 3
        assert [(c.id, c.question, c.expect) for c in loaded.cases] == [
            (c.id, c.question, c.expect) for c in expected.cases
        ]
    capsys.readouterr()
    plan.write_text(plan.read_text("utf8").replace("assisted-", "exported-"), "utf8")
    originals = {p: p.read_bytes() for p in Path.cwd().rglob("*.yaml")}
    assert _pilot(plan) == 0
    output = capsys.readouterr()
    assert not output.err and "synthetic" in output.out and "1 incorrect" in output.out
    assert baseline.read_text("utf8") == "untouched"
    assert all(p.read_bytes() == contents for p, contents in originals.items())
    report = Path("reports/pilot.md").read_text("utf8")
    assert "synthetic" in report and "Fictional" in report
    data = _results()
    assert data["sample"] == "synthetic" and data["reviewers"] == data["pairs"] == 2
    manual, assisted = data["manual"], data["assisted"]
    for method in (manual, assisted):
        assert method["verified_questions"] == method["covered_questions"] == 4
        assert method["paraphrases"] == 2 and method["accepted_cases"] == 6
        assert method["assignments"] == {"a": 1, "b": 1}
    assert manual["accuracy"] == 5 / 6 and assisted["accuracy"] == 1
    assert manual["owner_minutes"] == 30 and assisted["owner_minutes"] == 18
    assert data["comparison"]["saving_pct"] == 50
    assert "| Per correct case | 6.00 | 3.00 |" in report
    combined = json.dumps(data) + report + output.out
    for hidden in ("PRIVATE", "8200000", "5320", "q1-revenue", "reader-2", "Spain", "Approved Q1"):
        assert hidden not in combined
    assert _pilot(plan, "second") == 0
    for filename in ("pilot.json", "pilot.md"):
        assert (Path("reports") / filename).read_bytes() == (Path("second") / filename).read_bytes()


def test_time_file_in_observed_plan(plan, monkeypatch, capsys):
    # R41 scenario: Time active work
    # R41 scenario: Offline pilot report
    commands = iter(["preparation", "engineering", "pause", "drafting", "finish"])
    ticks = iter([100, 160, 280, 1000, 1120])
    monkeypatch.setattr("builtins.input", lambda _: next(commands))
    monkeypatch.setattr(benchmark_timer, "time", SimpleNamespace(monotonic=lambda: next(ticks)))
    args = ["benchmark", "time", "--out", "PRIVATE/activity.yaml"]
    assert main(args) == 0
    assert main(args) == 2  # Reject the occupied file before any more input.
    capsys.readouterr()
    raw = YAML().load(plan)
    raw["sample"] = "observed"
    raw["reviewers"][0]["manual"]["minutes"] = "activity.yaml"
    raw["reviewers"].pop()
    YAML().dump(raw, plan)
    assert _pilot(plan) == 0
    data = _results()
    assert data["manual"]["owner_minutes"] == 3
    assert data["manual"]["minutes"]["engineering"] == 2
    assert data["comparison"]["saving_pct"] is None
    assert "unbalanced_assignments" in data["comparison"]["warnings"]
    captured = capsys.readouterr()
    assert "observed" in captured.out and "Time difference unavailable" in captured.out
    assert "PRIVATE" not in captured.out + captured.err


def test_no_approvals_or_missing_control_rows(plan, capsys):
    # R41 scenario: Offline pilot report
    raw = YAML().load(plan)
    for reviewer in raw["reviewers"]:
        del reviewer["manual"]["suite"]
    YAML().dump(raw, plan)
    path = plan.with_name("control.yaml")
    material = YAML().load(path)
    material["evidence"] = []
    YAML().dump(material, path)
    assert _pilot(plan) == 0
    result = _results()
    assert result["manual"]["unsubmitted_questions"] == 4
    assert result["manual"]["minutes_per_accepted_case"] is None
    assert result["assisted"]["unresolved"] == 6
    assert "n/a" in capsys.readouterr().out
    assert "n/a" in Path("reports/pilot.md").read_text("utf8")


@pytest.mark.parametrize("change", ["invalid", "unsupported", "missing", "occupied", "overflow"])
def test_failed_pilot_is_private_and_never_overwrites(plan, change, capsys):
    # R41 scenario: Offline pilot report
    reports = Path("reports")
    if change == "occupied":
        reports.mkdir()
        (reports / "pilot.md").write_text("original", "utf8")
    elif change == "unsupported":
        suite = plan.with_name("manual-a.yaml")
        raw = YAML().load(suite)
        raw["cases"][0]["expect"].append({"contains": "PRIVATE"})
        YAML().dump(raw, suite)
    elif change == "overflow":
        raw = YAML().load(plan)
        for reviewer in raw["reviewers"]:
            reviewer["manual"]["minutes"]["drafting"] = 1e308
        YAML().dump(raw, plan)
    elif change == "missing":
        plan = plan.with_name("PRIVATE-missing.yaml")
    else:
        plan.write_text("invalid: PRIVATE\n", "utf8")
    assert _pilot(plan) == 2
    captured = capsys.readouterr()
    assert captured.err and "PRIVATE" not in captured.err + captured.out
    if change == "occupied":
        assert (reports / "pilot.md").read_text("utf8") == "original"
        assert not (reports / "pilot.json").exists()
    else:
        assert not reports.exists()


@pytest.mark.parametrize(
    "malformed",
    [
        "a: &PRIVATE 90892347\nb: &PRIVATE 10000000\n",
        "version: 1\nsample: !!bool PRIVATE\n",
        "version: 1\nsample: !!float PRIVATE\n",
        "%YAML 1.3\n---\nvalue: PRIVATE\n",
    ],
)
@pytest.mark.parametrize("filename", ["pilot.yaml", "control.yaml", "manual-b.yaml"])
def test_invalid_yaml_diagnostics_cannot_expose_sources(plan, capsys, recwarn, filename, malformed):
    # R41 scenario: Offline pilot report
    plan.with_name(filename).write_text(malformed, "utf8")
    assert _pilot(plan) == 2
    captured = capsys.readouterr()
    assert "PRIVATE" not in captured.err + captured.out
    assert not recwarn and not Path("reports").exists()


@pytest.mark.parametrize("value", ["true", "false", "'8200000'", ".inf", ".nan"])
def test_pilot_rejects_non_numeric_or_nonfinite_submission(plan, value, capsys):
    # R41 scenario: Independent case audit
    suite = plan.with_name("manual-a.yaml")
    suite.write_text(suite.read_text("utf8").replace("value: 8200000", f"value: {value}"), "utf8")
    assert _pilot(plan) == 2
    captured = capsys.readouterr()
    assert "PRIVATE" not in captured.err and "8200000" not in captured.err
    assert not Path("reports").exists()
