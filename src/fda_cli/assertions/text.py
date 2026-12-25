"""`contains`, `not_contains` and `regex` (R9). Accent- and case-insensitive by default."""

from __future__ import annotations

import re
import unicodedata

from fda_cli.assertions.base import EvalContext, Verdict, register
from fda_cli.suite.models import RegexSpec, ResolvedCase, TextSpec
from fda_cli.targets.base import AgentResponse


def normalize(text: str, case_sensitive: bool = False) -> str:
    decomposed = unicodedata.normalize("NFKD", text)
    stripped = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return stripped if case_sensitive else stripped.casefold()


def _found(spec: TextSpec, haystack: str) -> list[bool]:
    hay = normalize(haystack, spec.case_sensitive)
    return [normalize(v, spec.case_sensitive) in hay for v in spec.values]


@register("contains")
def check_contains(
    spec: TextSpec, case: ResolvedCase, resp: AgentResponse, ctx: EvalContext
) -> Verdict:
    found = _found(spec, resp.text)
    ok = all(found) if spec.mode == "all" else any(found)
    if ok:
        return Verdict("contains", "pass")
    missing = [v for v, f in zip(spec.values, found, strict=True) if not f]
    return Verdict("contains", "fail", f"missing: {missing}")


@register("not_contains")
def check_not_contains(
    spec: TextSpec, case: ResolvedCase, resp: AgentResponse, ctx: EvalContext
) -> Verdict:
    found = _found(spec, resp.text)
    present = [v for v, f in zip(spec.values, found, strict=True) if f]
    bad = bool(present) if spec.mode == "any" else all(found)
    if not bad:
        return Verdict("not_contains", "pass")
    return Verdict("not_contains", "fail", f"present: {present}")


@register("regex")
def check_regex(
    spec: RegexSpec, case: ResolvedCase, resp: AgentResponse, ctx: EvalContext
) -> Verdict:
    if re.search(spec.pattern, resp.text):
        return Verdict("regex", "pass")
    return Verdict("regex", "fail", f"pattern not found: {spec.pattern}")
