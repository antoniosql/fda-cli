"""Shared presentation of evaluation results without private evidence."""

from __future__ import annotations

from typing import Any

from fda_cli.consistency import KINDS
from fda_cli.metrics import QUERY_KINDS
from fda_cli.results import CaseResult, GateOutcome, RunResult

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
    # A provider or judge can echo earlier questions even in an error message.
    include_reasons = details and not case.turns
    for attempt in case.attempts:
        if attempt.error:
            if attempt.failed_turn is not None:
                issues.append(
                    f"target error at turn {attempt.failed_turn} of {len(case.turns) + 1}"
                )
            else:
                issues.append(attempt.error if include_reasons else "target error")
        for verdict in attempt.verdicts:
            if verdict.status in ("fail", "unclear", "skipped"):
                show_reason = include_reasons and verdict.kind not in QUERY_KINDS
                reason = verdict.reason if show_reason and verdict.reason else verdict.status
                issues.append(f"{verdict.kind}: {reason}")
    return ", ".join(dict.fromkeys(issues))


def rate(value: float | None) -> str:
    return "n/a" if value is None else f"{value:.1%}"


def metrics_summary(result: RunResult, *, metrics: dict[str, Any] | None = None) -> list[str]:
    m = result.metrics if metrics is None else metrics
    return attempt_summary(result, m, result.gate) + latency_summary(m["latency"], result.gate)


def _query_summary(checks: dict[str, int]) -> str:
    return (
        f"Query checks · {checks['evaluated']} evaluated · {checks['passed']} passed · "
        f"{checks['failed']} failed · {checks['skipped']} skipped"
    )


def attempt_summary(result: RunResult, m: dict[str, Any], gate: GateOutcome | None) -> list[str]:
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
    if checks := m.get("query_checks"):
        rows.append(_query_summary(checks))
        skipped = [c.id for c in result.cases if c.metrics.get("query_checks", {}).get("skipped")]
        if skipped:
            rows.append(f"Query checks skipped for {', '.join(skipped)}")
    if conv := m.get("conversations"):
        attempts = conv["planned"] if conv["planned"] is not None else "?"
        questions = conv["questions_planned"] if conv["questions_planned"] is not None else "?"
        rows.append(
            f"Conversations {conv['started']}/{attempts} started · "
            f"Questions {conv['questions_asked']}/{questions} asked across all cases"
        )
    if any(ref.frozen_at for c in result.cases for ref in c.references.values()):
        rows.append("Frozen data snapshot and reference history")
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
    if tasks := m.get("tasks"):
        rows.append(
            f"MCP tasks · {tasks['completed']} completed · {tasks['recovered']} recovered · "
            f"{tasks['recoveries']} recovery attempts"
        )
    return rows


def _seconds(value: float | None) -> str:
    return "n/a" if value is None else f"{value:.3f} s"


def latency_summary(
    stats: dict[str, Any], gate: GateOutcome | None, *, markdown: bool = False
) -> list[str]:
    """Keep the current distribution distinct from the comparable baseline subset."""
    lines = [
        f"Target latency · {stats['count']} measured · {stats['missing']} missing",
        f"Mean {_seconds(stats['mean_s'])} · median {_seconds(stats['median_s'])} · "
        f"std dev {_seconds(stats['stddev_s'])} · CV {rate(stats['cv'])}",
        " · ".join(f"{p} {_seconds(stats[p + '_s'])}" for p in ("p90", "p95", "p99")),
    ]
    if gate and gate.latency:
        comparison = gate.latency
        n = comparison["compared_cases"]
        delta = comparison["regression_pct"]
        change = "n/a" if delta is None else f"{delta:+.1f}%"
        lines.append(
            f"Comparable p95 {_seconds(comparison['p95_s'])} · "
            f"baseline {_seconds(comparison['baseline_p95_s'])} · "
            f"change {change} ({n} {'case' if n == 1 else 'cases'})"
        )
    if markdown:
        lines = ["- " + line for line in lines]
    if not stats["slowest"]:
        return lines
    if markdown:
        lines += [
            "",
            "| Slowest cases by mean | Measured | Mean | p95 |",
            "| --- | ---: | ---: | ---: |",
        ]
    else:
        lines.append("Slowest cases by mean latency")
    for row in stats["slowest"]:
        mean, p95 = _seconds(row["mean_s"]), _seconds(row["p95_s"])
        if markdown:
            lines.append(f"| `{row['id']}` | {row['count']} | {mean} | {p95} |")
        else:
            lines.append(f"  {row['id']} · {row['count']} measured · mean {mean} · p95 {p95}")
    return lines


def _agreement(counts: dict[str, Any]) -> str:
    return f"{rate(counts['rate'])} ({counts['matching']}/{counts['pairs']})"


def consistency_summary(stats: dict[str, Any], *, markdown: bool = False) -> list[str]:
    """Share only counts, author-defined identifiers and fixed comparison labels."""
    lines = []
    if markdown:
        lines += [
            "| Question pairs | Selected | Matching verdicts | Matching values |",
            "| --- | ---: | ---: | ---: |",
        ]
    for kind in KINDS:
        counts = stats[kind]
        n = counts["total"]
        verdicts, values = (_agreement(counts[key]) for key in ("verdict", "value"))
        if markdown:
            lines.append(f"| {kind.title()} | {n} | {verdicts} | {values} |")
        else:
            lines.append(
                f"{kind.title()} · {n} selected {'pair' if n == 1 else 'pairs'} · "
                f"matching verdicts {verdicts} · matching values {values}"
            )
    if markdown:
        lines.append("")
    reasons = {
        "non_decisive": "no decisive verdict",
        "unstable_verdict": "unstable verdict",
        "incomplete": "missing attempts",
        "missing_value": "missing value",
        "unstable_value": "unstable value",
        "different_units": "different units",
    }
    for group in stats["groups"]:
        members = group["members"]
        headline = (
            group["group"] + " · " + ", ".join(f"{name} ({lang})" for name, lang in members.items())
        )
        if not group["comparisons"]:
            headline += " · no selected pair"
        lines.append(("- " if markdown else "") + headline)
        for pair in group["comparisons"]:
            issues = []
            if pair["verdict"] == "different":
                issues.append("different verdicts")
            if pair["value"] == "different":
                issues.append("different values")
            if reason := pair["reason"]:
                measure = "pair" if pair["verdict"] == "unavailable" else "value"
                issues.append(f"{measure} unavailable ({reasons[reason]})")
            if issues:
                prefix = "  - " if markdown else "  "
                lines.append(f"{prefix}{pair['left']} vs {pair['right']} · {', '.join(issues)}")
    return lines


def case_rates(case: CaseResult) -> str:
    m = case.metrics
    n = m["counts"].get("pass", 0)
    pairs = m["verdict_pairs"]
    rows = [
        f"Pass {rate(m['attempt_pass_rate'])} ({n}/{m['decisive']})",
        f"Verdicts {rate(pairs['rate'])} ({pairs['matching']}/{pairs['pairs']} pairs)",
    ]
    if checks := m.get("query_checks"):
        rows.append(_query_summary(checks))
    for i, group in m["value_consistency"].items():
        rows.append(
            f"Value #{int(i) + 1} {rate(group['rate'])} "
            f"({group['matching']}/{group['pairs']} pairs)"
        )
    rows.extend(f"{label} {change:+.1f} pp" for label, change in case.deltas_pp.items())
    if m["latency"]["count"]:
        p95 = "p95 " + _seconds(m["latency"]["p95_s"])
        if case.latency_regression_pct is not None:
            p95 += f" ({case.latency_regression_pct:+.1f}%)"
        rows.append(p95)
    return "<br>".join(rows)
