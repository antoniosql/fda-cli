"""Shared presentation of evaluation results without private evidence."""

from __future__ import annotations

from fda_cli.results import CaseResult, RunResult

_DIAGNOSTICS = (
    "data_change",
    "outdated_expectation",
    "agent_regression",
    "missing_approval",
    "conflicting_approvals",
    "visibility_mismatch",
)


def diagnostics(case: CaseResult) -> list[str]:
    """Only known labels are safe to share from a private results file."""
    return [label for label in _DIAGNOSTICS if label in case.diagnostics]


def percentage(value: float | None) -> str:
    return "n/a" if value is None else f"{value:.0%}"


def case_counts(result: RunResult) -> str:
    counts = [f"{result.count(s)} {s}" for s in ("pass", "fail", "error", "unclear")]
    for status in ("skipped", "incomplete", "not_run"):
        if count := result.count(status):
            counts.append(f"{count} {status}")
    counts.append(f"{sum(c.unstable for c in result.cases)} unstable")
    return " · ".join(counts)


def check_summary(case: CaseResult, *, details: bool = False) -> str:
    """Raw reasons can contain extracted values, judge replies or target error text."""
    issues = diagnostics(case)
    if case.status == "incomplete":
        issues.append(f"{len(case.attempts)}/{case.repeat} attempts completed")
    for attempt in case.attempts:
        if attempt.error:
            issues.append(attempt.error if details else "target error")
        for verdict in attempt.verdicts:
            if verdict.status in ("fail", "unclear", "skipped"):
                reason = verdict.reason if details and verdict.reason else verdict.status
                issues.append(f"{verdict.kind}: {reason}")
    return ", ".join(dict.fromkeys(issues))


def rate(value: float | None) -> str:
    return "n/a" if value is None else f"{value:.1%}"


def metrics_summary(result: RunResult) -> list[str]:
    m = result.metrics
    counts = m["counts"]
    planned = m["planned"] if m["planned"] is not None else "?"
    rows = [
        f"Attempts {m['started']}/{planned} started · "
        + " · ".join(
            f"{counts.get(key, 0)} {key}" for key in ("pass", "fail", "error", "unclear", "skipped")
        ),
        f"Attempt pass rate {rate(m['attempt_pass_rate'])} "
        f"({counts.get('pass', 0)}/{m['decisive']})",
        f"Verdict consistency {rate(m['verdict_consistency'])} "
        f"({m['eligible_cases']}/{len(result.cases)} cases eligible)",
    ]
    if any(ref.frozen_at for c in result.cases for ref in c.references.values()):
        rows.append("Frozen data snapshot and reference history")
    gate = result.gate
    if gate and gate.compared_cases is not None:
        rows.append(
            f"Comparable cases {gate.compared_cases}/{len(result.cases)} · "
            f"pass rate {percentage(gate.pass_rate)} · "
            f"baseline {percentage(gate.baseline_pass_rate)}"
        )
    for key, stats in sorted(m["scores"].items()):
        # A one-observation group would disclose an individual score.
        mean = rate(stats["mean"]) if stats["count"] != 1 else "private"
        rows.append(f"{key} mean {mean} ({stats['count']} scored, {stats['missing']} unavailable)")
    usage = result.usage
    tokens = usage.judge_tokens if usage.judge_tokens is not None else "n/a"
    rows.append(f"{usage.judge_calls} judge calls · {tokens} tokens")
    return rows


def case_rates(case: CaseResult) -> str:
    m = case.metrics
    n = m["counts"].get("pass", 0)
    pairs = m["verdict_pairs"]
    rows = [
        f"Pass {rate(m['attempt_pass_rate'])} ({n}/{m['decisive']})",
        f"Verdicts {rate(pairs['rate'])} ({pairs['matching']}/{pairs['pairs']} pairs)",
    ]
    for i, group in m["value_consistency"].items():
        rows.append(
            f"Value #{int(i) + 1} {rate(group['rate'])} "
            f"({group['matching']}/{group['pairs']} pairs)"
        )
    rows.extend(f"{label} {change:+.1f} pp" for label, change in case.deltas_pp.items())
    return "<br>".join(rows)
