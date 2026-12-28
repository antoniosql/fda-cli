"""Pooled target timings, compatible baselines and opt-in p95 decisions."""

import json
import math
import sys
from dataclasses import replace

import pytest
from pydantic import ValidationError

from fda_cli.baseline import evaluate_gate
from fda_cli.config import GateConfig
from fda_cli.metrics import case_metrics
from fda_cli.performance import latencies
from fda_cli.references import Evidence
from fda_cli.results import AccessContext, Attempt, CaseResult, JsonlWriter, RunMeta, RunResult


def case(name, *times):
    return CaseResult(
        name,
        "sales",
        "suite.yaml",
        f"Private question {name}",
        "major",
        [],
        "majority",
        "pass",
        attempts=[Attempt("pass", t, answer="Private answer") for t in times],
        repeat=len(times),
        evaluation_hash=f"hash-{name}",
    )


def run(*cases):
    return RunResult(
        RunMeta("sales", "lab", "remote", "start", target_hash="target", concurrency=2),
        list(cases),
    )


def test_distribution():
    # R46 scenario: Distribution and coverage
    result = run(*(case(f"case-{i}", *range(i, i + 10)) for i in range(1, 101, 10)))
    timing = result.metrics["latency"]
    assert timing["count"] == 100 and timing["missing"] == 0
    assert timing["mean_s"] == timing["median_s"] == 50.5
    assert timing["p90_s"] == 90 and timing["p95_s"] == 95 and timing["p99_s"] == 99
    assert timing["stddev_s"] == pytest.approx(math.sqrt(833.25))
    assert timing["cv"] == pytest.approx(math.sqrt(833.25) / 50.5)


def test_only_measured_response_times():
    # R46 scenario: Distribution and coverage
    attempts = [
        Attempt(s, t)
        for s, t in zip(("pass", "fail", "skipped", "unclear"), [2, 1, 4, 3], strict=True)
    ]
    invalid = [None, "5", True, False, -1, float("inf"), float("nan"), 10**400, [], {}]
    attempts.extend(Attempt("pass", t) for t in invalid)
    attempts.extend([Attempt("error", 9), Attempt("fail", 9, error="private")])
    assert latencies(attempts) == [2, 1, 4, 3]
    metrics = case_metrics(attempts, len(attempts) + 1)
    timing = metrics["latency"]
    assert metrics["unstarted"] == 1
    assert timing["count"] == 4 and timing["missing"] == len(invalid) + 2
    assert timing["median_s"] == 2.5 and timing["p95_s"] == 4
    json.dumps(timing, allow_nan=False)


def test_degenerate_distributions():
    # R46 scenario: Distribution and coverage
    empty = run().metrics["latency"]
    assert empty["count"] == empty["missing"] == 0 and not empty["slowest"]
    assert all(value is None for key, value in empty.items() if key.endswith("_s"))
    assert empty["cv"] is None
    zero = case("zero", 0, 0).metrics["latency"]
    assert zero["cv"] is None and zero["stddev_s"] == zero["p95_s"] == 0
    single = case("single", 0.3).metrics["latency"]
    assert single["cv"] == single["stddev_s"] == 0 and single["mean_s"] == 0.3
    large = case("large", sys.float_info.max, sys.float_info.max).metrics["latency"]
    assert large["median_s"] == large["mean_s"] == sys.float_info.max


def test_slowest():
    # R46 scenario: Slowest questions
    cases = [case(key, 1) for key in ("e", "d", "c", "b", "a")]
    result = run(*cases, case("quick", 0.4), case("missing", None), case("slow", 1, 3))
    slowest = result.metrics["latency"]["slowest"]
    assert [row["id"] for row in slowest] == ["slow", "a", "b", "c", "d"]
    assert slowest[0] == {"id": "slow", "count": 2, "mean_s": 2, "p95_s": 3}
    assert "Private" not in json.dumps(slowest)
    assert run(case("none", None)).metrics["latency"]["slowest"] == []


@pytest.mark.parametrize("key", ["max_p95_latency_s", "max_latency_regression_pct"])
@pytest.mark.parametrize("bad", [True, False, -0.01, float("nan"), float("inf"), "2"])
def test_strict_limits(key, bad):
    # R46 scenario: Optional p95 limits
    with pytest.raises(ValidationError):
        GateConfig(**{key: bad})


def test_compatible_gate_boundaries_and_reset():
    # R46 scenario: Optional p95 limits
    old = run(case("a", 0.1))
    current = run(case("a", 0.12))
    assert evaluate_gate(current, old, GateConfig()).passed
    at_limit = GateConfig(max_p95_latency_s=0.12, max_latency_regression_pct=20)
    gate = evaluate_gate(current, old, at_limit)
    assert gate.passed and gate.latency == {
        "compared_cases": 1,
        "p95_s": 0.12,
        "baseline_p95_s": 0.1,
        "regression_pct": 20,
    }
    assert current.cases[0].latency_regression_pct == 20
    assert "latency" not in current.cases[0].deltas_pp
    over = GateConfig(max_p95_latency_s=0.119, max_latency_regression_pct=19.99)
    gate = evaluate_gate(current, old, over)
    assert not gate.passed and len(gate.reasons) == 2
    gate = evaluate_gate(current, None, over)
    assert not gate.passed and gate.latency is None and len(gate.reasons) == 1
    assert current.cases[0].latency_regression_pct is None
    faster = evaluate_gate(old, current, GateConfig(max_latency_regression_pct=0))
    assert faster.passed and faster.latency["regression_pct"] == pytest.approx(-100 / 6)


def test_absent_and_zero_evidence():
    # R46 scenario: Optional p95 limits
    settings = GateConfig(max_p95_latency_s=10, max_latency_regression_pct=0)
    current = run(case("a", 4))
    zero = evaluate_gate(current, run(case("a", 0)), settings)
    assert zero.passed and "zero" in zero.warnings[-1]
    assert zero.latency["baseline_p95_s"] == 0 and zero.latency["regression_pct"] is None
    assert current.cases[0].latency_regression_pct is None
    empty = evaluate_gate(run(case("a", None)), current, settings)
    assert empty.passed and empty.latency["compared_cases"] == 0
    assert empty.latency["p95_s"] is None and empty.latency["regression_pct"] is None
    assert len(empty.warnings) == 2


def test_extreme_percent_change_remains_a_failure():
    # R46 scenario: Optional p95 limits
    gate = evaluate_gate(
        run(case("a", 1e100)), run(case("a", 1e-300)), GateConfig(max_latency_regression_pct=100)
    )
    assert not gate.passed and gate.latency["regression_pct"] is None
    json.dumps(gate.latency, allow_nan=False)


def test_pooled_timings_exclude_unmatched_questions():
    # R46 scenario: Comparable performance
    old = run(case("a", *([1] * 10)), case("b", *([1] * 9)), case("c", 2), case("removed", 98))
    current = run(case("c", 99), case("b", *([1] * 9)), case("a", *([2] * 10)), case("new", 106))
    gate = evaluate_gate(
        current, old, GateConfig(max_p95_latency_s=50, max_latency_regression_pct=99)
    )
    # Overall p95 is 99 seconds. The paired p95 uses the 19th of 20 observations.
    assert current.metrics["latency"]["p95_s"] == 99
    assert not gate.passed and len(gate.reasons) == 2
    assert gate.latency == {
        "compared_cases": 3,
        "p95_s": 2,
        "baseline_p95_s": 1,
        "regression_pct": 100,
    }
    assert [c.latency_regression_pct for c in current.cases] == [4850, 0, 100, None]


@pytest.mark.parametrize(
    "change",
    [
        {"agent": "other"},
        {"environment": "prod"},
        {"mode": "native"},
        {"target_hash": None},
        {"target_hash": "different"},
        {"concurrency": None},
        {"concurrency": 4},
        {"judge_hash": "other"},
        {"judge_model": "unknown"},
        {"access": AccessContext("a", "sales", "one", "1" * 64, "2" * 64, "3" * 64, 1, 1)},
    ],
)
def test_matching_context_required(change):
    # R46 scenario: Comparable performance
    now, old = run(case("a", 2)), run(case("a", 1))
    old.meta = replace(old.meta, **change)
    gate = evaluate_gate(now, old, GateConfig(max_p95_latency_s=1, max_latency_regression_pct=5))
    assert not gate.passed and len(gate.reasons) == 1 and gate.warnings
    assert gate.latency["compared_cases"] == 0 and now.cases[0].latency_regression_pct is None


@pytest.mark.parametrize(
    "change",
    [
        {"question": "different"},
        {"evaluation_hash": None},
        {"evaluation_hash": "different"},
        {"repeat": 2.0},
        {"repeat": 3},
        {"attempts": [Attempt("pass", 1)]},
        {"status": "incomplete"},
        {"attempts": [Attempt("pass", 1), Attempt("pass", None)]},
        {"attempts": [Attempt("error", 1), Attempt("pass", 1)]},
    ],
)
def test_require_matching_complete_attempts(change):
    # R46 scenario: Comparable performance
    old = run(case("a", 1), replace(case("b", 1, 1), **change))
    now = run(case("a", 1), case("b", 9, 9))
    gate = evaluate_gate(now, old, GateConfig(max_latency_regression_pct=0))
    assert gate.passed and gate.latency["compared_cases"] == 1
    assert now.cases[0].latency_regression_pct == 0 and now.cases[1].latency_regression_pct is None


@pytest.mark.parametrize(
    "changed", [{"snapshot": "other"}, {"visibility": "other"}, {"identity": "other"}]
)
def test_reference_compatibility(changed):
    # R46 scenario: Comparable performance
    evidence = Evidence(
        "orders",
        "latest",
        None,
        {"metric": "sales"},
        identity="one",
        visibility="all",
        snapshot="same",
        revision="first",
        approved_at="2025-01-01T00:00:00Z",
        amount="100",
    )
    old, now = run(case("a", 1)), run(case("a", 2))
    old.cases[0].references["0"] = evidence
    now.cases[0].references["0"] = replace(evidence, **changed)
    cfg = GateConfig(max_latency_regression_pct=0)
    assert evaluate_gate(now, old, cfg).passed
    assert now.cases[0].latency_regression_pct is None
    now.cases[0].references["0"] = evidence
    assert not evaluate_gate(now, old, cfg).passed
    assert now.cases[0].latency_regression_pct == 100


def test_replay(tmp_path):
    # R46 scenario: Performance reports and replay
    now = run(case("a", 2, 4))
    now.gate = evaluate_gate(now, run(case("a", 1, 2)), GateConfig(max_latency_regression_pct=20))
    tmp = tmp_path / "results.jsonl"
    writer = JsonlWriter(tmp)
    try:
        writer.write(now.cases[0])
    finally:
        writer.close()
    assert json.loads(tmp.read_text("utf8"))["metrics"]["latency"]["mean_s"] == 3
    data = now.to_dict()
    data["cases"][0]["metrics"]["latency"] = {"mean_s": "Private"}
    replay = RunResult.from_dict(data)
    assert replay.cases[0].metrics["latency"]["mean_s"] == 3
    assert replay.gate == now.gate and not replay.gate.passed
    assert replay.metrics["latency"] == now.metrics["latency"]
    for field in ("concurrency", "target_hash"):
        del data["meta"][field]
    del data["gate"]["latency"]
    del data["cases"][0]["metrics"]["latency"]
    del data["cases"][0]["latency_regression_pct"]
    legacy = RunResult.from_dict(data)
    assert legacy.cases[0].metrics["latency"]["p95_s"] == 4
    assert legacy.gate.latency is None and not legacy.gate.passed


@pytest.mark.parametrize(
    "field", ["p95_s", "compared_cases", "regression_pct", "latency_regression_pct"]
)
def test_reject_unsafe_saved_comparison(field):
    # R46 scenario: Performance reports and replay
    now = run(case("a", 3))
    now.gate = evaluate_gate(now, run(case("a", 2)), GateConfig())
    data = now.to_dict()
    record = data["cases"][0] if field == "latency_regression_pct" else data["gate"]["latency"]
    record[field] = "Private"
    with pytest.raises(ValueError):
        RunResult.from_dict(data)
