"""Compare observed readings across variants without inspecting raw answers (R44)."""

from __future__ import annotations

import re
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from fda_cli.results import Attempt, CaseResult, VerdictRecord


_VALUE_CHECKS = {"numeric_range", "percentage_change", "table_cell", "date_interval"}
_Value = Decimal | tuple[date, date]
_Readings = dict[tuple[int, str], tuple[str | None, _Value]]


def _reading(verdict: VerdictRecord) -> tuple[str | None, _Value]:
    # Private results can also come from a file. Invalid evidence is never a match.
    details = verdict.details
    if verdict.status not in ("pass", "fail"):
        raise ValueError
    if verdict.kind == "date_interval":
        start, end = details.get("start"), details.get("end")
        if not isinstance(start, str) or not isinstance(end, str):
            raise ValueError
        interval = date.fromisoformat(start), date.fromisoformat(end)
        if (
            interval[0].isoformat() != start
            or interval[1].isoformat() != end
            or interval[0] > interval[1]
        ):
            raise ValueError
        return None, interval
    unit, amount = details.get("unit"), details.get("matched")
    if unit is not None and (not isinstance(unit, str) or not unit.strip()):
        raise ValueError
    if isinstance(amount, bool) or not isinstance(amount, int | float | str):
        raise ValueError
    # R43 preserves a decimal string when a JSON float would lose precision.
    if isinstance(amount, str) and not re.fullmatch(r"-?[0-9]+(?:\.[0-9]+)?", amount):
        raise ValueError
    value = Decimal(str(amount))
    if not value.is_finite():
        raise ValueError
    return unit, value


def _readings(attempt: Attempt) -> _Readings:
    readings = {}
    for index, verdict in enumerate(attempt.verdicts):
        if not isinstance(verdict.details, dict):
            raise ValueError
        if verdict.kind == "numeric":
            if "scope" not in verdict.details:
                continue
            if not isinstance(verdict.details["scope"], dict) or not verdict.details["scope"]:
                raise ValueError
        elif verdict.kind not in _VALUE_CHECKS:
            continue
        if verdict.details.get("index", index) != index:
            raise ValueError
        readings[index, verdict.kind] = _reading(verdict)
    return readings


def compare_values(left: CaseResult, right: CaseResult) -> tuple[str, str | None]:
    """Compare two verdict-eligible variants once, regardless of their repeat counts."""
    if not left.attempts or not right.attempts:
        return "unavailable", "missing_value"
    try:
        a = [_readings(attempt) for attempt in left.attempts]
        b = [_readings(attempt) for attempt in right.attempts]
    except (ValueError, InvalidOperation):
        return "unavailable", "missing_value"
    samples = a + b
    if any(sample.keys() != a[0].keys() for sample in samples):
        return "unavailable", "missing_value"
    if not a[0]:
        return "not_applicable", None
    if any(len({s[key][0] for s in samples}) > 1 for key in a[0]):
        return "unavailable", "different_units"
    if any(s != rows[0] for rows in (a, b) for s in rows[1:]):
        return "unavailable", "unstable_value"
    return ("match" if a[0] == b[0] else "different"), None
