"""Verify bounded figures, percentage changes and explicit calendar intervals (R42)."""

from __future__ import annotations

import re
from datetime import date
from itertools import pairwise

from fda_cli.assertions.base import EvalContext, Verdict, analytical_verdict, register
from fda_cli.assertions.numeric import analytical_within, observed_number, read_amount
from fda_cli.suite.models import (
    DateIntervalSpec,
    NumericRangeSpec,
    NumericScope,
    PercentageChangeSpec,
    ResolvedCase,
)
from fda_cli.targets.base import AgentResponse


@register("numeric_range")
def check_range(
    spec: NumericRangeSpec, case: ResolvedCase, resp: AgentResponse, ctx: EvalContext
) -> Verdict:
    code, value, unit = read_amount(resp.text, spec.scope, mode="numeric_range")
    if value is not None:
        code = "matched" if spec.min <= float(value) <= spec.max else "outside_range"
    return analytical_verdict("numeric_range", code, matched=observed_number(value), unit=unit)


@register("percentage_change")
def check_change(
    spec: PercentageChangeSpec, case: ResolvedCase, resp: AgentResponse, ctx: EvalContext
) -> Verdict:
    scope = spec.scope.model_copy(update={"unit": "%"}) if spec.scope else NumericScope(unit="%")
    code, value, unit = read_amount(resp.text, scope, mode="percentage_change")
    if value is not None:
        ok = analytical_within(float(value), spec.expected, spec.abs_tol, spec.rel_tol)
        code = "matched" if ok else "change_mismatch"
    return analytical_verdict(
        "percentage_change", code, matched=observed_number(value), expected=spec.expected, unit=unit
    )


_DATE = re.compile(r"(?<!\w)[0-9]{4}-[0-9]{2}-[0-9]{2}(?!\w)")
_SEPARATORS = {"to", "through", "until", "a", "al", "hasta", "-", "–", "—", ".."}


def _connected(line: str, left: re.Match[str], right: re.Match[str]) -> bool:
    separator = line[left.end() : right.start()].strip()
    if separator in _SEPARATORS:
        return True
    # "and" on its own can join two unrelated dates.
    prefix = line[: left.start()]
    return bool(
        (separator == "and" and re.search(r"\bbetween\s*$", prefix))
        or (separator == "y" and re.search(r"\bentre\s*$", prefix))
    )


@register("date_interval")
def check_dates(
    spec: DateIntervalSpec, case: ResolvedCase, resp: AgentResponse, ctx: EvalContext
) -> Verdict:
    intervals: list[tuple[str, str]] = []
    for line in resp.text.casefold().splitlines():
        for left, right in pairwise(_DATE.finditer(line)):
            if _connected(line, left, right):
                intervals.append((left.group(), right.group()))
    if not intervals:
        return analytical_verdict("date_interval", "interval_missing")
    if len(intervals) > 1:
        return analytical_verdict("date_interval", "ambiguous_interval", intervals=intervals)
    start, end = intervals[0]
    try:
        actual = date.fromisoformat(start), date.fromisoformat(end)
    except ValueError:
        code = "invalid_date"
    else:
        code = "matched" if actual == (spec.start, spec.end) else "interval_mismatch"
    return analytical_verdict("date_interval", code, start=start, end=end)
