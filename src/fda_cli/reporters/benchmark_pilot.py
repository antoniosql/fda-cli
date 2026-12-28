"""Aggregate R41 reports. Keep private plan and case details out of both views."""

from typing import Any

from fda_cli.reporters.summary import rate

_REASONS = {
    "unbalanced_assignments": "The two assignment orders have different reviewer counts.",
    "unresolved_evidence": "At least one check lacks unambiguous control evidence.",
    "different_verified_questions": "The verified questions or their frequencies differ.",
    "no_correct_cases": "At least one method has no correct cases.",
}


def _minutes(value: float | None) -> str:
    return "n/a" if value is None else f"{value:.2f}"


def _title(result: dict[str, Any]) -> str:
    return (
        f"Benchmark pilot · {result['sample']} · {result['reviewers']} reviewers"
        f" · {result['pairs']} matched pairs"
    )


def _comparison(result: dict[str, Any]) -> str:
    comparison = result["comparison"]
    if comparison["warnings"]:
        reasons = " ".join(_REASONS[code] for code in comparison["warnings"])
        return f"Time difference unavailable. {reasons}"
    saved = comparison["minutes_saved_per_correct_case"]
    if saved == 0:
        return "Both methods took the same owner time per correct case."
    direction = "lower" if saved > 0 else "higher"
    return (
        f"Owner time per correct case was {abs(comparison['saving_pct']):.1f}% {direction} "
        f"with assistance (a difference of {abs(saved):.2f} minutes)."
    )


def _limitation(result: dict[str, Any]) -> str:
    if result["sample"] == "synthetic":
        return "Fictional sessions and timings. Use only to test the measurement procedure."
    return "Results describe these sessions only. Review wording and sources separately."


def summary(result: dict[str, Any]) -> str:
    lines = [_title(result), _limitation(result)]
    for method in ("manual", "assisted"):
        m = result[method]
        lines.append(
            f"{method.capitalize()} · {m['owner_minutes']:.2f} owner min · "
            f"{m['accepted_cases']} accepted · {m['correct']} correct · "
            f"{m['incorrect']} incorrect · {m['unresolved']} unresolved · "
            f"{rate(m['accuracy'])} accuracy · "
            f"{m['verified_questions']}/{m['assigned_questions']} questions verified"
        )
    return "\n".join([*lines, _comparison(result)])


def render(result: dict[str, Any]) -> str:
    lines = [
        f"# {_title(result)}",
        "",
        _limitation(result),
        "",
        "| Quality and coverage | Manual | Assisted |",
        "| --- | ---: | ---: |",
    ]
    methods = (result["manual"], result["assisted"])
    for label, key in (
        ("Accepted cases", "accepted_cases"),
        ("Correct checks", "correct"),
        ("Incorrect checks", "incorrect"),
        ("Unresolved checks", "unresolved"),
        ("Accuracy among resolved checks", "accuracy"),
        ("Assigned questions", "assigned_questions"),
        ("Questions covered", "covered_questions"),
        ("Questions without a submission", "unsubmitted_questions"),
        ("Coverage", "coverage"),
        ("Questions with a correct check", "verified_questions"),
        ("Verified coverage", "verified_coverage"),
        ("Distinct questions across reviewers", "unique_questions"),
        ("Additional phrasings", "paraphrases"),
    ):
        values = [
            rate(m[key]) if key in ("accuracy", "coverage", "verified_coverage") else str(m[key])
            for m in methods
        ]
        lines.append(f"| {label} | {values[0]} | {values[1]} |")
    lines += [
        "",
        "Coverage counts each assigned question once per reviewer. Accuracy excludes "
        "unresolved checks. The audit compares fixed numeric values and their scope.",
        "",
        "| Time in minutes | Manual | Assisted |",
        "| --- | ---: | ---: |",
    ]
    for label, key in (
        ("Preparation", "preparation"),
        ("Drafting", "drafting"),
        ("Verification", "verification"),
        ("Corrections", "corrections"),
        ("Total owner time", "owner_minutes"),
        ("Per accepted case", "minutes_per_accepted_case"),
        ("Per correct case", "minutes_per_correct_case"),
        ("Per verified question", "minutes_per_verified_question"),
        ("Model wait (separate)", "model_wait"),
        ("Engineering (separate)", "engineering"),
    ):
        times = [_minutes(m[key] if key in m else m["minutes"][key]) for m in methods]
        lines.append(f"| {label} | {times[0]} | {times[1]} |")
    lines += ["", _comparison(result), ""]
    return "\n".join(lines)
