"""Response timings and like-for-like p95 changes for R46."""

from __future__ import annotations

import math
import statistics
import sys
from collections.abc import Iterable, Sequence
from decimal import Decimal
from typing import TYPE_CHECKING, Any, TypedDict, TypeGuard

if TYPE_CHECKING:
    from fda_cli.config import GateConfig
    from fda_cli.results import Attempt, CaseResult, GateOutcome, RunResult


class LatencyComparison(TypedDict):
    compared_cases: int
    p95_s: float | None
    baseline_p95_s: float | None
    regression_pct: float | None


def finite_number(value: object) -> TypeGuard[int | float]:
    # Checking the bounds also rejects JSON integers too large to convert to float.
    return (
        isinstance(value, int | float)
        and not isinstance(value, bool)
        and -sys.float_info.max <= value <= sys.float_info.max
    )


def latencies(attempts: Iterable[Attempt]) -> list[float]:
    """Include timed answers of every verdict, excluding target failures."""
    return [
        float(a.latency_s)
        for a in attempts
        if a.status != "error"
        and a.error is None
        and a.latency_s is not None
        and finite_number(a.latency_s)
        and a.latency_s >= 0
    ]


def _rank(ordered: list[float], percentile: int) -> float | None:
    """Nearest rank, matching the lab's ceil(p * n / 100) convention."""
    return ordered[(percentile * len(ordered) - 1) // 100] if ordered else None


def latency_stats(attempts: Sequence[Attempt]) -> dict[str, Any]:
    samples = sorted(latencies(attempts))
    count = len(samples)
    mean = statistics.mean(samples) if count else None
    spread = statistics.pstdev(samples) if count else None
    # mean avoids overflow when both middle observations are large.
    middle = samples[(count - 1) // 2 : count // 2 + 1]
    return {
        "count": count,
        "missing": len(attempts) - count,
        "mean_s": mean,
        "median_s": statistics.mean(middle) if count else None,
        "p90_s": _rank(samples, 90),
        "p95_s": _rank(samples, 95),
        "p99_s": _rank(samples, 99),
        "stddev_s": spread,
        "cv": spread / mean if mean and spread is not None else None,
    }


def slowest(cases: Sequence[CaseResult]) -> list[dict[str, Any]]:
    rows = []
    for case in cases:
        stats = case.metrics["latency"]
        if stats["count"]:
            rows.append({"id": case.id, **{k: stats[k] for k in ("count", "mean_s", "p95_s")}})
    return sorted(rows, key=lambda row: (-row["mean_s"], row["id"]))[:5]


def _change(now: float | None, before: float | None) -> float | None:
    if now is None or not before:
        return None
    # Preserve equality at decimal thresholds such as 0.1 s -> 0.12 s (+20%).
    old = Decimal(str(before))
    value = float((Decimal(str(now)) - old) * 100 / old)
    return value if math.isfinite(value) else None


def _compare(pairs: Iterable[tuple[CaseResult, CaseResult]]) -> LatencyComparison:
    current: list[float] = []
    previous: list[float] = []
    count = 0
    for case, before in pairs:
        today = latencies(case.attempts)
        old = latencies(before.attempts)
        if not today or len(today) != case.repeat or len(old) != before.repeat:
            continue
        count += 1
        case.latency_regression_pct = _change(_rank(sorted(today), 95), _rank(sorted(old), 95))
        current.extend(today)
        previous.extend(old)
    p95 = _rank(sorted(current), 95)
    base = _rank(sorted(previous), 95)
    return LatencyComparison(
        compared_cases=count,
        p95_s=p95,
        baseline_p95_s=base,
        regression_pct=_change(p95, base),
    )


def evaluate_latency(
    current: RunResult,
    pairs: Iterable[tuple[CaseResult, CaseResult]] | None,
    cfg: GateConfig,
    out: GateOutcome,
) -> None:
    if (limit := cfg.max_p95_latency_s) is not None:
        times = latencies(a for case in current.cases for a in case.attempts)
        p95 = _rank(sorted(times), 95)
        if p95 is None:
            out.warnings.append("p95 latency unavailable: no measured responses")
        elif p95 > limit:
            out.reasons.append(f"p95 latency {p95:g} s exceeds {limit:g} s")
    if pairs is None:
        return  # The ordinary gate already warns when there is no baseline.
    out.latency = _compare(pairs)
    change = out.latency["regression_pct"]
    if not out.latency["compared_cases"]:
        if cfg.max_latency_regression_pct is not None:
            out.warnings.append("p95 latency comparison skipped: no comparable timings")
    elif out.latency["baseline_p95_s"] == 0:
        out.warnings.append("p95 latency regression unavailable: baseline p95 is zero")
    elif change is None:
        # A decrease is bounded by -100%. Only an increase can overflow here.
        if cfg.max_latency_regression_pct is not None:
            out.reasons.append(f"p95 latency increase exceeds {cfg.max_latency_regression_pct:g}%")
        else:
            out.warnings.append("p95 latency regression outside the supported numeric range")
    elif cfg.max_latency_regression_pct is not None and change > cfg.max_latency_regression_pct:
        out.reasons.append(
            f"p95 latency increased {change:g}% (max {cfg.max_latency_regression_pct:g}%)"
        )
