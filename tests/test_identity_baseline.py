"""Identity-specific evidence and local baseline isolation (R45)."""

import json
from dataclasses import replace

import pytest

from fda_cli.baseline import (
    access_baseline_file,
    baseline_file,
    comparable,
    evaluate_gate,
    same_access,
    update_baseline,
)
from fda_cli.cli import main
from fda_cli.config import GateConfig
from fda_cli.references import Evidence
from fda_cli.reporters import junit, markdown
from fda_cli.results import (
    AccessContext,
    Attempt,
    CaseResult,
    GateOutcome,
    RunMeta,
    RunResult,
    VerdictRecord,
)

ACCESS = AccessContext(
    "private-profile",
    "private-visibility",
    "private-snapshot",
    "a" * 64,
    "b" * 64,
    "c" * 64,
    57231,
    57231,
)


def run(access=ACCESS, status="pass", **meta):
    case = CaseResult(
        "orders",
        "sales",
        "suite.yaml",
        "Visible orders?",
        "major",
        [],
        "majority",
        status,
        attempts=[Attempt(status, answer="PRIVATE", verdicts=[VerdictRecord("numeric", status)])],
        repeat=1,
        evaluation_hash="checks",
    )
    info = RunMeta("sales", "lab", "remote", "start", finished_at="end", access=access)
    return RunResult(replace(info, **meta), [case], gate=GateOutcome(passed=status == "pass"))


def test_private_context_and_legacy_results(tmp_path, capsys):
    # R45 scenario: Isolated identity baselines
    result = run()
    path = tmp_path / "results.json"
    result.write(path)
    saved = RunResult.read(path)
    assert saved.meta.access == ACCESS
    assert json.loads(path.read_text("utf8"))["meta"]["access"]["observed_rows"] == 57231
    directory = tmp_path / "base"
    assert main(["baseline", "update", "--dir", str(directory), "--from", str(path)]) == 0
    target = access_baseline_file(directory, result.meta)
    assert target.parent == directory / "identities"
    assert target.read_bytes() == path.read_bytes()
    shared = markdown.render(saved, saved.gate) + junit.render(saved) + capsys.readouterr().out
    for private in (
        ACCESS.profile,
        ACCESS.visibility,
        ACCESS.snapshot,
        ACCESS.principal_hash,
        "57231",
    ):
        assert private not in shared
    legacy = run(None)
    assert "access" not in legacy.to_dict()["meta"]
    legacy.write(path)
    ordinary = update_baseline(path, directory)
    assert ordinary == baseline_file(directory, "sales")
    assert ordinary.read_bytes() == path.read_bytes()
    assert RunResult.read(target).meta.access == ACCESS


@pytest.mark.parametrize(
    "changed",
    [
        {"access": None},
        {"access": replace(ACCESS, profile="other")},
        {"access": replace(ACCESS, principal_hash="1" * 64)},
        {"access": replace(ACCESS, target_hash="2" * 64)},
        {"access": replace(ACCESS, control_hash="3" * 64)},
        {"access": replace(ACCESS, visibility="other")},
        {"access": replace(ACCESS, snapshot="other")},
        {"access": replace(ACCESS, expected_rows=0, observed_rows=0)},
        {"environment": "prod"},
        {"mode": "native"},
        {"agent": "other"},
    ],
)
def test_mismatched_comparisons_are_symmetric(changed, tmp_path):
    # R45 scenario: Isolated identity baselines
    if run(**changed).meta.access is not None:
        assert access_baseline_file(tmp_path, run().meta) != access_baseline_file(
            tmp_path, run(**changed).meta
        )
    for first, second in ((changed, {}), ({}, changed)):
        current, previous = run(status="fail", **first), run(**second)
        case = current.cases[0]
        case.deltas_pp = {"attempt_pass_rate": -100}
        case.diagnostics = ["data_change", "agent_regression"]
        assert not same_access(current.meta, previous.meta)
        assert not comparable(current, previous)[0]
        decision = evaluate_gate(current, previous, GateConfig())
        assert decision.passed and decision.baseline_pass_rate is None
        assert not decision.regressions and "identity context" in decision.warnings[0]
        assert case.baseline_status == "excluded"
        assert not case.deltas_pp and not case.diagnostics
        case.severity = "critical"
        assert evaluate_gate(current, previous, GateConfig()).reasons == [
            "critical cases failing: orders"
        ]


def test_no_foreign_data_change_diagnostic():
    # R45 scenario: Isolated identity baselines
    current, previous = run(), run(None)
    for result, amount in ((current, "9"), (previous, "19")):
        result.cases[0].references["0"] = Evidence(
            "source",
            "latest",
            None,
            {},
            visibility="v",
            revision=amount,
            approved_at="2025-01-01",
            amount=amount,
        )
    assert evaluate_gate(current, previous, GateConfig()).passed
    assert not current.cases[0].diagnostics


def test_same_profile_regression_and_changed_check(tmp_path):
    # R45 scenario: Isolated identity baselines
    zero = replace(ACCESS, observed_rows=0, expected_rows=0)
    current, baseline = run(zero, status="fail"), run(zero)
    path = tmp_path / "results.json"
    baseline.write(path)
    before = RunResult.read(update_baseline(path, tmp_path / "base"))
    assert same_access(current.meta, before.meta)
    gate = evaluate_gate(current, before, GateConfig())
    assert not gate.passed and gate.regressions == ["orders"]
    assert gate.compared_cases == 1 and current.cases[0].deltas_pp["attempt_pass_rate"] == -100
    current.cases[0].evaluation_hash = "changed"
    gate = evaluate_gate(current, before, GateConfig())
    assert gate.passed and not current.cases[0].deltas_pp
    assert not gate.regressions and current.cases[0].baseline_status == "excluded"


@pytest.mark.parametrize(
    "invalid",
    [
        {"profile": "../other"},
        {"visibility": ""},
        {"snapshot": " "},
        {"principal_hash": "identity"},
        {"target_hash": None},
        {"control_hash": "g" * 64},
        {"observed_rows": -1},
        {"expected_rows": True},
        {"observed_rows": "57231"},
        {"observed_rows": 99},
    ],
)
def test_invalid_or_failed_control_is_never_saved(tmp_path, invalid, capsys):
    # R45 scenario: Isolated identity baselines
    data = run().to_dict()
    data["meta"]["access"].update(invalid)
    path = tmp_path / "results.json"
    path.write_text(json.dumps(data), "utf8")
    directory = tmp_path / "base"
    assert main(["baseline", "update", "--dir", str(directory), "--from", str(path)]) == 2
    assert not directory.exists() and "private-profile" not in capsys.readouterr().err


def test_incomplete_or_foreign_baseline_not_replaced(tmp_path):
    # R45 scenario: Isolated identity baselines
    directory = tmp_path / "base"
    result, path = run(), tmp_path / "results.json"
    result.write(path)
    target = access_baseline_file(directory, result.meta)
    run(None).write(target)
    original = target.read_bytes()
    with pytest.raises(ValueError):
        update_baseline(path, directory)
    assert target.read_bytes() == original
    target.unlink()
    case = result.cases[0]
    for invalid in (
        replace(result, gate=None),
        replace(result, cases=[]),
        replace(result, cases=[replace(case, repeat=2)]),
        replace(result, cases=[replace(case, status="not_run")]),
        replace(result, cases=[replace(case, attempts=[Attempt("error")])]),
        replace(result, cases=[replace(case, agent="other")]),
        run(None, agent="../outside"),
    ):
        invalid.write(path)
        with pytest.raises(ValueError):
            update_baseline(path, directory)
    assert not target.exists() and not (tmp_path / "outside.json").exists()


def test_legacy_update_cannot_overwrite_profile_via_custom_directory(tmp_path):
    # R45 scenario: Isolated identity baselines
    path = tmp_path / "results.json"
    run().write(path)
    target = update_baseline(path, tmp_path / "base")
    original = target.read_bytes()
    run(None, agent=target.stem).write(path)
    with pytest.raises(ValueError):
        update_baseline(path, target.parent)
    assert target.read_bytes() == original
