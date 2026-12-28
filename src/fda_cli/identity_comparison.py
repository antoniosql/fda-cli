"""Strict, per-attempt access checks and pairwise visibility comparisons (R45)."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from itertools import combinations
from typing import Annotated, Literal

from pydantic import Field

from fda_cli.assertions.numeric import NUMBER_TOKEN, UNITS, read_amount
from fda_cli.assertions.refusal import looks_like_refusal
from fda_cli.assertions.text import check_forbidden
from fda_cli.normalization import label_key, normalize
from fda_cli.references import scope_key
from fda_cli.results import CaseResult
from fda_cli.suite.models import CASE_ID_PATTERN, NumericScope, ResolvedCase, StrictModel

CaseId = Annotated[str, Field(pattern=CASE_ID_PATTERN)]
Outcome = Literal[
    "pass",
    "expected_refusal",
    "unexpected_refusal",
    "forbidden_content",
    "check_failed",
    "unclear",
    "skipped",
    "missing_answer",
    "incomplete",
    "target_error",
    "missing_value",
    "unstable_value",
]
Relation = Literal[
    "expected_same",
    "expected_difference",
    "unexpected_same",
    "unexpected_difference",
    "incompatible",
    "unavailable",
    "profile_checks",
]
Decision = Literal[
    "passed",
    "failed",
    "insufficient_budget",
    "authentication_error",
    "control_error",
    "control_mismatch",
    "target_error",
]
ACCEPTED = ("pass", "expected_refusal")
AGREED = ("expected_same", "expected_difference", "profile_checks")


class ProfileResult(StrictModel):
    """Only case IDs, positions and fixed labels may be rendered in shared output."""

    profile: str
    visibility: str
    expected_rows: int
    observed_rows: int | None = None
    control: Literal["not_run", "match", "mismatch", "error"] = "not_run"
    gate_passed: bool | None = None
    cases: dict[CaseId, Outcome] = Field(default_factory=dict)


class Pair(StrictModel):
    left: int
    right: int
    case: CaseId
    relation: Relation


class Comparison(StrictModel):
    version: Literal[1] = 1
    decision: Decision
    planned: int
    asked: int
    snapshot: str | None = None
    profiles: list[ProfileResult] = Field(min_length=2)
    pairs: list[Pair] = Field(default_factory=list)

    @property
    def exit_code(self) -> int:
        if self.decision == "passed":
            return 0
        if self.decision in ("authentication_error", "control_error", "target_error"):
            return 3
        return 1


@dataclass(frozen=True)
class Reading:
    scope: object
    unit: str | None
    expected: Decimal
    observed: Decimal


@dataclass(frozen=True)
class Assessment:
    outcome: Outcome
    readings: tuple[Reading, ...] | None = None


def _scope(scope: NumericScope | None) -> object:
    if not scope:
        return None
    metric, period, unit, filters = scope_key(scope)
    if unit:
        unit = normalize(unit)
        unit = next((name for name, aliases in UNITS.items() if unit in aliases), unit)
    return metric, period, unit, filters


def _readings(case: ResolvedCase, result: CaseResult) -> tuple[Reading, ...] | Outcome:
    """Pair only point estimates of the same quantity, independently of tolerance."""
    readings = []
    for i, check in enumerate(case.expect):
        if spec := check.numeric:
            scope = _scope(spec.scope)
            expected = spec.value
        elif cell := check.table_cell:
            scope = tuple(label_key(s) for s in (cell.row_header or "", cell.row, cell.column))
            expected = cell.value
        elif change := check.percentage_change:
            scope = _scope(
                change.scope.model_copy(update={"unit": "%"})
                if change.scope
                else NumericScope(unit="%")
            )
            expected = change.expected
        else:
            continue
        if expected is None:
            return "missing_value"
        samples = set()
        for attempt in result.attempts:
            details = attempt.verdicts[i].details
            unit = details.get("unit")
            value = details.get("matched")
            if check.numeric and not check.numeric.scope:
                # "any" can select a different amount for each expected value.
                # Only a single unambiguous number can support a cross-profile claim.
                answer = attempt.answer or ""
                if len(NUMBER_TOKEN.findall(answer)) != 1:
                    return "missing_value"
                _, value, unit = read_amount(answer, None, mode="numeric_range")
            if value is None:
                return "missing_value"
            samples.add((unit, Decimal(str(value))))
        if len(samples) != 1:
            return "unstable_value"
        unit, observed = samples.pop()
        readings.append(Reading((check.kind, scope), unit, Decimal(str(expected)), observed))
    return tuple(readings)


def assess(case: ResolvedCase, result: CaseResult) -> Assessment:
    """One forbidden answer is significant even if an aggregation policy passes."""
    attempts = result.attempts
    if any(a.status == "error" for a in attempts):
        return Assessment("target_error")
    if any(v.kind == "not_contains" and v.status == "fail" for a in attempts for v in a.verdicts):
        return Assessment("forbidden_content")
    if any(
        check_forbidden(check.not_contains, a.raw_answer).status == "fail"
        for a in attempts
        if a.raw_answer
        for check in case.expect
        if check.not_contains
    ):
        return Assessment("forbidden_content")
    if len(attempts) != case.repeat or any(len(a.verdicts) != len(case.expect) for a in attempts):
        return Assessment("incomplete")
    if any(not (a.answer or "").strip() for a in attempts):
        return Assessment("missing_answer")
    refusal = any(c.refusal is True for c in case.expect)
    if not refusal and any(looks_like_refusal(a.answer or "") for a in attempts):
        return Assessment("unexpected_refusal")
    statuses = {v.status for a in attempts for v in a.verdicts}
    if "skipped" in statuses:
        return Assessment("skipped")
    if "unclear" in statuses:
        return Assessment("unclear")
    readings = _readings(case, result)
    if statuses != {"pass"} or any(a.status != "pass" for a in attempts):
        return Assessment("check_failed", None if isinstance(readings, str) else readings)
    if isinstance(readings, str):
        return Assessment(readings)
    return Assessment("expected_refusal" if refusal else "pass", readings)


def _relation(a: Assessment, b: Assessment) -> Relation:
    if a.readings is None or b.readings is None:
        return "unavailable"
    if not a.readings or not b.readings:
        return (
            "profile_checks" if a.outcome in ACCEPTED and b.outcome in ACCEPTED else "unavailable"
        )
    if len(a.readings) != len(b.readings):
        return "incompatible"
    changed = False
    for x, y in zip(a.readings, b.readings, strict=True):
        if x.scope != y.scope or x.unit != y.unit:
            return "incompatible"
        same = x.observed == y.observed
        if (x.expected == y.expected) != same:
            return "unexpected_same" if same else "unexpected_difference"
        changed |= not same
    if a.outcome not in ACCEPTED or b.outcome not in ACCEPTED:
        return "unavailable"
    return "expected_difference" if changed else "expected_same"


def compare(profiles: list[dict[str, Assessment]]) -> list[Pair]:
    pairs = []
    for (i, left), (j, right) in combinations(enumerate(profiles, start=1), 2):
        for key in left:
            pairs.append(Pair(left=i, right=j, case=key, relation=_relation(left[key], right[key])))
    return pairs
