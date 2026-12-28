"""R11 coverage and comparisons use the actual query verdicts of each repetition."""

from dataclasses import replace

import pytest
from pydantic import ValidationError

from fda_cli.baseline import evaluate_gate
from fda_cli.config import GateConfig
from fda_cli.results import Attempt, CaseResult, RunMeta, RunResult, VerdictRecord


def _case(name="orders", status="pass", *, seconds=1, plain=False):
    attempts = []
    for _ in range(2):
        checks = [VerdictRecord("numeric", "pass")]
        if not plain:
            checks.extend(
                [
                    VerdictRecord("query_contains", status, "PRIVATE reason"),
                    VerdictRecord("query_not_contains", "pass"),
                ]
            )
        attempts.append(Attempt(status, seconds, "PRIVATE answer", verdicts=checks))
    return CaseResult(
        name,
        "sales",
        "suite.yaml",
        "PRIVATE question",
        "major",
        [],
        "all",
        status,
        attempts=attempts,
        repeat=2,
        evaluation_hash="checks",
        query_checks=0 if plain else 2,
    )


def _run(*cases):
    meta = RunMeta("sales", "lab", "remote", "start", target_hash="target", concurrency=2)
    return RunResult(meta, list(cases))


@pytest.mark.parametrize("value", [0, 1, None, "true", "false", 1.0, []])
def test_missing_query_requires_a_boolean(value):
    # R11 scenario: Optional coverage rule
    with pytest.raises(ValidationError):
        GateConfig(fail_on_missing_query=value)


def test_skipped_query_coverage_is_opt_in_and_does_not_change_verdicts():
    # R11 scenario: Optional coverage rule
    mixed = _case()
    mixed.attempts[1].verdicts[-1].status = "skipped"
    only = _case("trace", "skipped")
    for attempt in only.attempts:
        attempt.verdicts = [VerdictRecord("query_contains", "skipped", "PRIVATE reason")]
    only.query_checks = 1
    other = _case("other", plain=True)
    other.attempts[0].verdicts.append(VerdictRecord("other", "skipped"))
    run = _run(mixed, only, other)
    assert evaluate_gate(run, None, GateConfig()).passed
    gate = evaluate_gate(run, None, GateConfig(fail_on_missing_query=True))
    assert not gate.passed and gate.reasons == ["missing generated query evidence: orders, trace"]
    assert mixed.status == "pass" and only.status == "skipped"
    assert mixed.attempts[1].verdicts[-1].status == "skipped"
    assert "PRIVATE" not in repr(gate)


def test_missing_query_preserves_other_absolute_rules():
    # R11 scenario: Optional coverage rule
    failing = _case(status="fail", seconds=4)
    failing.severity = "critical"
    failing.attempts[1].verdicts[-1].status = "skipped"
    pending = replace(_case("later"), attempts=[], status="not_run", metrics={})
    cfg = GateConfig(fail_on_missing_query=True, max_p95_latency_s=1)
    gate = evaluate_gate(_run(failing, pending), _run(_case()), cfg)
    assert not gate.passed and not gate.regressions
    assert "missing generated query evidence: orders" in gate.reasons
    assert "critical cases failing: orders" in gate.reasons
    assert any("budget exhausted" in r for r in gate.reasons)
    assert any("p95 latency" in r for r in gate.reasons)


@pytest.mark.parametrize("side", ["baseline", "current"])
@pytest.mark.parametrize(
    "change",
    [
        "skipped",
        "unavailable",
        "truncated",
        "redistributed",
        "kind",
        "target-error",
        "no-marker",
        "count",
        "fingerprint",
        "no-fingerprint",
        "question",
        "repeat",
        "no-repeat",
    ],
)
def test_unusable_query_pair_isolated_from_peers_and_timing(side, change):
    # R11 scenario: Comparable query evidence
    before, after = _case(), _case(status="fail", seconds=99)
    altered = before if side == "baseline" else after
    first, last = altered.attempts
    if change == "skipped":
        last.verdicts[-1].status = "skipped"
    elif change == "unavailable":
        last.verdicts[-1].status = "unclear"
    elif change == "truncated":
        last.verdicts.pop()
    elif change == "redistributed":
        first.verdicts.append(last.verdicts.pop())
    elif change == "kind":
        last.verdicts[-1].kind = "query_contains"
    elif change == "target-error":
        last.status, last.error, last.verdicts = "error", "PRIVATE failure", []
    elif change == "no-marker":
        altered.query_checks = 0
    elif change == "count":
        altered.query_checks = 3
    elif change == "fingerprint":
        altered.evaluation_hash = "different"
        altered.advanced = True
    elif change == "no-fingerprint":
        altered.evaluation_hash = None
    elif change == "question":
        altered.question = "PRIVATE different question"
    elif change == "repeat":
        altered.attempts.pop()
    else:
        altered.repeat = None

    after.latency_regression_pct = 25
    after.deltas_pp = {"attempt_pass_rate": -70}
    old = _run(before, _case("compatible"), _case("plain", plain=True))
    current = _run(after, _case("compatible"), _case("plain", plain=True))
    gate = evaluate_gate(current, old, GateConfig(max_latency_regression_pct=0))
    assert gate.passed and not gate.regressions and "PRIVATE" not in repr(gate)
    assert gate.compared_cases == gate.latency["compared_cases"] == 2
    assert gate.pass_rate == gate.baseline_pass_rate == 1
    assert gate.latency["regression_pct"] == 0
    assert after.baseline_status == "excluded" and after.comparison_exclusion
    assert not after.deltas_pp and after.latency_regression_pct is None


def test_legacy_query_verdict_without_marker_does_not_compare_against_a_plain_case():
    # R11 scenario: Comparable query evidence
    data = _run(_case()).to_dict()
    previous = data["cases"][0]
    del previous["query_checks"]
    previous["metrics"] = {}
    old = RunResult.from_dict(data)
    plain = _case(status="fail", plain=True, seconds=100)
    gate = evaluate_gate(_run(plain), old, GateConfig(max_latency_regression_pct=0))
    assert gate.passed and gate.compared_cases == gate.latency["compared_cases"] == 0
    assert gate.pass_rate is gate.baseline_pass_rate is None
    assert plain.baseline_status == "excluded"


def test_changed_query_can_trigger_regression_alongside_incomplete_evidence():
    # R11 scenario: Comparable query evidence
    old = _run(_case(), _case("other"))
    failing = _case(status="fail", seconds=2)
    skipped = _case("other", seconds=500)
    skipped.attempts[0].verdicts[1].status = "skipped"
    current = _run(failing, skipped)
    gate = evaluate_gate(current, old, GateConfig(max_latency_regression_pct=20))
    assert not gate.passed and gate.regressions == ["orders"]
    assert gate.compared_cases == gate.latency["compared_cases"] == 1
    assert gate.pass_rate == 0 and gate.baseline_pass_rate == 1
    assert failing.deltas_pp["attempt_pass_rate"] == -100
    assert failing.latency_regression_pct == gate.latency["regression_pct"] == 100
    assert skipped.baseline_status == "excluded"
    assert "PRIVATE" not in repr(gate)
