"""Comparable follow-ups use declared questions and evaluator settings (R7)."""

from dataclasses import replace

import pytest

from fda_cli.baseline import evaluate_gate
from fda_cli.config import GateConfig
from fda_cli.references import Evidence
from fda_cli.results import Attempt, CaseResult, RunMeta, RunResult, TurnRecord

QUESTIONS = ("PRIVATE sales by year?", "PRIVATE only in Spain?")


def _case(name, status="pass", seconds=1, *, turns=QUESTIONS, prior="PRIVATE answer"):
    return CaseResult(
        name,
        "sales",
        "cases.yaml",
        "What about last year?",
        "major",
        [],
        "majority",
        status,
        turns=list(turns),
        attempts=[
            Attempt(
                status,
                seconds,
                answer="19" if status == "pass" else "17",
                turns=[TurnRecord(f"{prior} {i}", 90) for _ in turns],
            )
            for i in range(2)
        ],
        repeat=2,
        evaluation_hash="checks",
    )


def _run(*cases):
    return RunResult(
        RunMeta("sales", "lab", "remote", "start", target_hash="target", concurrency=2),
        list(cases),
    )


@pytest.mark.parametrize(
    "change",
    [
        {"turns": list(reversed(QUESTIONS))},
        {"turns": ["PRIVATE different question?"]},
        {"question": "PRIVATE different final question?"},
        {"evaluation_hash": None},
        {"evaluation_hash": ""},
        {"evaluation_hash": "different", "advanced": True},
    ],
)
def test_changed_context_excludes_only_its_pair(change):
    # R7 scenario: Comparable conversations
    before = replace(_case("changed", turns=change.get("turns", QUESTIONS)), **change)
    after = _case("changed", "fail", 120)
    # Stale evidence from a previous comparison must be cleared too.
    after.deltas_pp = {"attempt_pass_rate": -100}
    after.latency_regression_pct = 100
    old = _run(before, _case("same"), _case("plain", turns=()))
    current = _run(after, _case("same"), _case("plain", turns=()))
    gate = evaluate_gate(current, old, GateConfig(max_latency_regression_pct=0))
    assert gate.passed and gate.regressions == []
    assert gate.compared_cases == 2 and gate.pass_rate == gate.baseline_pass_rate == 1
    assert gate.latency["compared_cases"] == 2 and gate.latency["regression_pct"] == 0
    assert after.baseline_status == "excluded" and after.comparison_exclusion
    assert not after.deltas_pp and after.latency_regression_pct is None
    assert "PRIVATE" not in repr(gate)
    after.severity = "critical"
    gate = evaluate_gate(current, old, GateConfig(max_p95_latency_s=60))
    assert not gate.passed and len(gate.reasons) == 2
    assert any("critical" in reason for reason in gate.reasons)
    assert any("p95 latency" in reason for reason in gate.reasons)


@pytest.mark.parametrize("legacy_first", [True, False])
def test_missing_turns_never_compare_to_a_conversation(legacy_first):
    # R7 scenario: Comparable conversations
    data = _run(_case("sales", turns=())).to_dict()
    del data["cases"][0]["turns"]
    for attempt in data["cases"][0]["attempts"]:
        del attempt["turns"]
    old, current = RunResult.from_dict(data), _run(_case("sales", "fail", 20))
    if not legacy_first:
        old, current = current, old
    gate = evaluate_gate(current, old, GateConfig(max_latency_regression_pct=0))
    assert gate.passed and not gate.regressions
    assert gate.compared_cases == gate.latency["compared_cases"] == 0
    assert gate.pass_rate is gate.baseline_pass_rate is None
    assert current.cases[0].baseline_status == "excluded" and not current.cases[0].deltas_pp


def test_different_generated_answers_preserve_regression_and_elapsed_time():
    # R7 scenario: Comparable conversations
    previous = _run(_case("same", prior="PRIVATE old"), _case("changed"))
    old = RunResult.from_dict(previous.to_dict())
    after = _case("same", "fail", 3, prior="PRIVATE new")
    current = _run(after, replace(_case("changed"), advanced=True, evaluation_hash="new"))
    gate = evaluate_gate(current, old, GateConfig(max_latency_regression_pct=50))
    assert not gate.passed and gate.regressions == ["same"]
    assert gate.compared_cases == 1 and gate.pass_rate == 0 and gate.baseline_pass_rate == 1
    assert after.deltas_pp["attempt_pass_rate"] == -100
    assert after.latency_regression_pct == 200
    assert gate.latency == {
        "compared_cases": 1,
        "p95_s": 3,
        "baseline_p95_s": 1,
        "regression_pct": 200,
    }


def test_changed_conversation_cannot_explain_a_reference_change():
    # R7 scenario: Comparable conversations
    old, current = _case("sales"), _case("sales", "fail", turns=QUESTIONS[::-1])
    for case, amount in ((old, "19"), (current, "17")):
        case.references["0"] = Evidence(
            "orders",
            "latest",
            None,
            {},
            visibility="all",
            revision=amount,
            approved_at="2025-01-01",
            amount=amount,
        )
    gate = evaluate_gate(_run(current), _run(old), GateConfig())
    assert gate.compared_cases == 0 and not current.diagnostics
