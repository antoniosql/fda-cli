"""Standalone evaluation report (R15). Answer excerpts require explicit opt-in."""

from __future__ import annotations

from fda_cli.reporters.summary import (
    attempt_summary,
    case_counts,
    case_rates,
    check_summary,
    consistency_summary,
    latency_summary,
    percentage,
)
from fda_cli.results import CaseResult, GateOutcome, RunResult


def _table(cases: list[CaseResult], details: bool) -> list[str]:
    rows = [
        "| Case | Severity | Status | Attempts | Metrics | Detail |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for c in cases:
        attempts = ", ".join(a.status for a in c.attempts)
        detail = check_summary(c, details=details)[:180]
        if details:
            for index, attempt in enumerate(c.attempts, start=1):
                if attempt.answer:
                    detail += f"<br>Attempt {index} ({attempt.status}): {attempt.answer[:200]!r}"
        detail = detail.replace("|", r"\|").replace("\n", " ")
        rows.append(
            f"| `{c.id}` | {c.severity} | {c.status} | {attempts or '-'} | "
            f"{case_rates(c)} | {detail or '-'} |"
        )
    return rows


def render(result: RunResult, gate: GateOutcome | None, *, details: bool = False) -> str:
    m = result.meta
    lines = [
        "# Identity profile evaluation"
        if m.access
        else f"# Evaluation of `{m.agent}` · `{m.environment}`",
        "",
        f"Pass rate **{percentage(result.pass_rate)}** · {case_counts(result)}",
        "",
    ]
    if gate is None:
        lines.append("Threshold decision unavailable in this results file.")
    else:
        verdict = "PASSED" if gate.passed else "FAILED"
        summary = f"Thresholds **{verdict}**"
        if gate.compared_cases is None:
            summary += f" · baseline {percentage(gate.baseline_pass_rate)}"
        lines.append(summary)
        for reason in gate.reasons:
            lines.append(f"- **Failed** · {reason}")
        for warning in gate.warnings:
            lines.append(f"- Warning · {warning}")
    lines.append("")

    metrics = result.metrics
    lines += [
        "## Attempt and judge metrics",
        "",
        *["- " + row for row in attempt_summary(result, metrics, gate)],
        "",
        "## Response times",
        "",
        *latency_summary(metrics["latency"], gate, markdown=True),
        "",
    ]
    if stats := metrics.get("consistency"):
        lines += [
            "## Consistency across questions",
            "",
            *consistency_summary(stats, markdown=True),
            "",
        ]
    groups = [
        ("Regressions", "regression"),
        ("Fixed", "fixed"),
        ("Unstable", "unstable"),
        ("Still failing", "still_failing"),
    ]
    remaining = result.cases
    for title, key in groups:
        cases = [c for c in remaining if c.baseline_status == key]
        if cases:
            lines += [f"## {title}", "", *_table(cases, details), ""]
            remaining = [c for c in remaining if c.baseline_status != key]
    if remaining:
        title = "Cases" if len(remaining) == len(result.cases) else "Other cases"
        lines += [f"## {title}", "", *_table(remaining, details), ""]

    lines += [
        "## Run details",
        "",
        f"- {result.usage.questions_asked} questions",
        f"- Judge `{m.judge_model or 'none'}` (hash `{m.judge_hash or '-'}`)",
        f"- fda-cli {m.tool_version} · {m.mode} mode · {m.started_at}",
    ]
    if m.git_sha:
        lines.append(f"- Commit `{m.git_sha[:8]}`")
    return "\n".join(lines) + "\n"
