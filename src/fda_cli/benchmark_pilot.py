"""Audit two sets of reviewed benchmarks against the same local control (R41)."""

from __future__ import annotations

import math
from collections import Counter, defaultdict
from typing import TYPE_CHECKING, Any

from fda_cli.config import ConfigError
from fda_cli.metrics import ratio
from fda_cli.references import ScopeKey, scope_key
from fda_cli.suite.benchmark_pilot import PHASES, LoadedPilot, LoadedSession

if TYPE_CHECKING:
    from fda_cli.suite.benchmark import Material, Request
    from fda_cli.suite.models import ResolvedCase


def _control(material: Material) -> dict[str, tuple[Request, float | None]]:
    """IDs carry revision identity because exported suites contain fixed values."""
    rows: dict[tuple[ScopeKey, str | None], set[float]] = defaultdict(set)
    for row in material.evidence:
        rows[scope_key(row.scope), row.revision].add(row.value)
    control = {}
    for request in material.requests:
        values = rows[scope_key(request.scope), request.revision]
        target = next(iter(values)) if len(values) == 1 else None
        for suffix in ("", "-alt"):
            control[request.id + suffix] = (request, target)
    return control


def _audit(case: ResolvedCase, request: Request, target: float | None) -> str:
    numeric = case.expect[0].numeric
    if (
        len(case.expect) != 1
        or numeric is None
        or numeric.reference is not None
        or numeric.scope is None
        or numeric.value is None
        or any(
            v is not None and not math.isfinite(v)
            for v in (numeric.value, numeric.abs_tol, numeric.rel_tol)
        )
    ):
        raise ConfigError("each pilot case needs exactly one fixed, scoped numeric check")
    if target is None:
        return "unresolved"
    # Tolerances apply to future agent answers. A benchmark must record the control itself.
    if scope_key(numeric.scope) != scope_key(request.scope) or numeric.value != target:
        return "incorrect"
    return "correct"


def _summarise(
    sessions: list[LoadedSession],
    questions_per_session: int,
    control: dict[str, tuple[Request, float | None]],
) -> tuple[dict[str, Any], Counter[str]]:
    outcomes: Counter[str] = Counter()
    covered: Counter[str] = Counter()
    verified: Counter[str] = Counter()
    assignments = Counter(session.group for session in sessions)
    for session in sessions:
        # A request with two phrasings counts once for this reviewer. The next
        # reviewer may independently cover the very same business question.
        submitted: set[str] = set()
        correct: set[str] = set()
        wording: set[tuple[str, str]] = set()
        for case in session.cases:
            request, target = control[case.id]
            key = request.id, " ".join(case.question.casefold().split())
            if key in wording:
                raise ConfigError("pilot paraphrases must use distinct wording")
            wording.add(key)
            submitted.add(request.id)
            outcome = _audit(case, request, target)
            outcomes[outcome] += 1
            if outcome == "correct":
                correct.add(request.id)
        covered.update(submitted)
        verified.update(correct)

    planned = questions_per_session * len(sessions)
    accepted = outcomes.total()
    checked = accepted - outcomes["unresolved"]
    try:
        minutes = {
            phase: math.fsum(getattr(s.minutes, phase) for s in sessions) for phase in PHASES
        }
        active = math.fsum(s.minutes.owner_minutes for s in sessions)
    except OverflowError:
        raise ConfigError("pilot minutes exceed the supported range") from None
    return {
        "sessions": len(sessions),
        "assignments": {"a": assignments["a"], "b": assignments["b"]},
        "minutes": minutes,
        "owner_minutes": active,
        "accepted_cases": accepted,
        "correct": outcomes["correct"],
        "incorrect": outcomes["incorrect"],
        "unresolved": outcomes["unresolved"],
        "accuracy": ratio(outcomes["correct"], checked),
        "assigned_questions": planned,
        "covered_questions": covered.total(),
        "unique_questions": len(covered),
        "verified_questions": verified.total(),
        "unsubmitted_questions": planned - covered.total(),
        "paraphrases": accepted - covered.total(),
        "coverage": ratio(covered.total(), planned),
        "verified_coverage": ratio(verified.total(), planned),
        "minutes_per_accepted_case": ratio(active, accepted),
        "minutes_per_correct_case": ratio(active, outcomes["correct"]),
        "minutes_per_verified_question": ratio(active, verified.total()),
    }, verified


def measure(pilot: LoadedPilot) -> dict[str, Any]:
    """Return aggregates only. Do not retain request, reviewer or source identifiers."""
    control = _control(pilot.material)
    size = len(pilot.plan.pairs)
    manual, left = _summarise([s for s in pilot.sessions if s.method == "manual"], size, control)
    assisted, right = _summarise(
        [s for s in pilot.sessions if s.method == "assisted"], size, control
    )
    warnings = []
    if manual["assignments"]["a"] != manual["assignments"]["b"]:
        warnings.append("unbalanced_assignments")
    if manual["unresolved"] or assisted["unresolved"]:
        warnings.append("unresolved_evidence")
    # Equal headline rates can hide two different sets of verified questions.
    if left != right:
        warnings.append("different_verified_questions")
    before, after = manual["minutes_per_correct_case"], assisted["minutes_per_correct_case"]
    if not before or not after:
        warnings.append("no_correct_cases")
    saved = None if warnings else before - after
    percent = None if saved is None else saved / before * 100
    if percent is not None and not math.isfinite(percent):
        raise ConfigError("pilot time difference exceeds the supported range")
    return {
        "version": 1,
        "sample": pilot.plan.sample,
        "reviewers": len(pilot.plan.reviewers),
        "pairs": size,
        "manual": manual,
        "assisted": assisted,
        "comparison": {
            "warnings": warnings,
            "minutes_saved_per_correct_case": saved,
            "saving_pct": percent,
        },
    }
