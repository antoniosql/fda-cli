"""Descriptive evidence for attempts, saved runs and comparison (R27)."""

from __future__ import annotations

import hashlib
import json
from collections import Counter, defaultdict
from collections.abc import Iterable
from typing import TYPE_CHECKING, Any

from fda_cli.consistency import variant_metrics
from fda_cli.performance import latency_stats, slowest

if TYPE_CHECKING:
    from fda_cli.assertions.base import EvalContext
    from fda_cli.config import JudgeConfig
    from fda_cli.results import Attempt, CaseResult
    from fda_cli.suite.models import ResolvedCase


def fingerprint(data: object) -> str:
    payload = json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(payload.encode()).hexdigest()


def case_hash(case: ResolvedCase) -> str:
    return fingerprint(
        [
            case.question,
            case.expected_answer,
            case.repeat,
            case.policy,
            case.turns,
            [a.model_dump(mode="json", exclude_none=True) for a in case.expect],
        ]
    )


def judge_hash(ctx: EvalContext, cfg: JudgeConfig, cases: Iterable[ResolvedCase]) -> str | None:
    from fda_cli.assertions.refusal import REFUSAL_JUDGE_PROMPT

    if not ctx.judge:
        return None
    prompts = set()
    for case in cases:
        for assertion in case.expect:
            if assertion.llm_judge and assertion.llm_judge.prompt:
                prompts.add(assertion.llm_judge.prompt)
            if assertion.refusal:
                prompts.add(REFUSAL_JUDGE_PROMPT)
    return fingerprint(
        {
            "endpoint": cfg.endpoint,
            "model": cfg.model,
            "protocol": cfg.protocol,
            "temperature": cfg.temperature,
            "json_mode": cfg.json_mode if ctx.scorers else None,
            "prompt": ctx.judge.prompt,
            "prompts": sorted(prompts),
            "scorers": {k: v.settings for k, v in ctx.scorers.items()},
        }
    )


def ratio(num: int | float, den: int) -> float | None:
    return num / den if den else None


def agreement(samples: Iterable[object]) -> dict[str, Any]:
    counts = Counter(samples)
    n = counts.total()
    total = n * (n - 1) // 2
    equal = sum(k * (k - 1) // 2 for k in counts.values())
    return {"pairs": total, "matching": equal, "rate": ratio(equal, total)}


def _counts(attempts: list[Attempt], planned: int | None) -> dict[str, Any]:
    counts = Counter(a.status for a in attempts)
    eligible = counts["pass"] + counts["fail"] + counts["error"]
    result: dict[str, Any] = {
        "planned": planned,
        "started": len(attempts),
        "unstarted": planned - len(attempts) if planned is not None else None,
        "counts": dict(counts),
        "decisive": eligible,
        "attempt_pass_rate": ratio(counts["pass"], eligible),
    }
    recoveries = [
        a.task_recoveries
        for a in attempts
        if type(a.task_recoveries) is int and a.task_recoveries >= 0
    ]
    if recoveries:
        result["tasks"] = {
            "completed": len(recoveries),
            "recovered": sum(n > 0 for n in recoveries),
            "recoveries": sum(recoveries),
        }
    return result


def case_metrics(attempts: list[Attempt], planned: int | None) -> dict[str, Any]:
    result = _counts(attempts, planned)
    result["latency"] = latency_stats(attempts)
    verdicts = agreement(a.status for a in attempts if a.status in {"pass", "fail"})
    result.update(verdict_consistency=verdicts["rate"], verdict_pairs=verdicts)
    values: dict[str, dict[str | None, list[object]]] = defaultdict(lambda: defaultdict(list))
    for attempt in attempts:
        for i, v in enumerate(attempt.verdicts):
            if v.kind == "numeric" and "scope" in v.details:
                observations = values[str(i)]
                if "matched" in v.details:
                    observations[v.details.get("unit")].append(v.details["matched"])
    # Values from different units never form a comparable pair.
    result["value_consistency"] = {}
    for index, groups in values.items():
        by_unit = [agreement(group) for group in groups.values()]
        total = sum(g["pairs"] for g in by_unit)
        equal = sum(g["matching"] for g in by_unit)
        result["value_consistency"][index] = {
            "pairs": total,
            "matching": equal,
            "rate": ratio(equal, total),
        }
    return result


def run_metrics(cases: list[CaseResult]) -> dict[str, Any]:
    planned = (
        sum(c.repeat or 0 for c in cases) if all(c.repeat is not None for c in cases) else None
    )
    attempts = [a for c in cases for a in c.attempts]
    result = _counts(attempts, planned)
    result["latency"] = {**latency_stats(attempts), "slowest": slowest(cases)}
    rates = [
        c.metrics["verdict_consistency"]
        for c in cases
        if c.metrics.get("verdict_consistency") is not None
    ]
    result.update(verdict_consistency=ratio(sum(rates), len(rates)), eligible_cases=len(rates))
    scores: dict[str, dict[str, Any]] = {}
    for attempt in attempts:
        for v in attempt.verdicts:
            key = v.details.get("metric_id")
            if not key:
                continue
            # A run has one configured adapter per metric. Keep different thresholds separate.
            threshold = v.details["threshold"]
            group = scores.setdefault(
                f"{key}@{threshold}",
                {
                    "count": 0,
                    "missing": 0,
                    "sum": 0.0,
                    "verdicts": {},
                },
            )
            counts = group["verdicts"]
            counts[v.status] = counts.get(v.status, 0) + 1
            if (value := v.details.get("score")) is None:
                group["missing"] += 1
            else:
                group["count"] += 1
                group["sum"] += value
    for group in scores.values():
        group["mean"] = ratio(group.pop("sum"), group["count"])
    result["scores"] = scores
    if consistency := variant_metrics(cases):
        result["consistency"] = consistency
    return result


def changes(now: dict[str, Any], before: dict[str, Any]) -> dict[str, float]:
    deltas = {}
    for key in ("attempt_pass_rate", "verdict_consistency"):
        if now.get(key) is not None and before.get(key) is not None:
            deltas[key] = 100 * (now[key] - before[key])
    for i, group in now.get("value_consistency", {}).items():
        old = before.get("value_consistency", {}).get(i, {}).get("rate")
        if old is not None and group["rate"] is not None:
            deltas[f"value_consistency.{i}"] = 100 * (group["rate"] - old)
    return deltas
