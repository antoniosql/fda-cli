"""`numeric`: some number in the answer is within tolerance of the expected value (R9).

Numbers are normalised for es-ES ("19.968.887,95") and en-US ("19,968,887.95"). A token with a
single separator followed by exactly three digits ("1.234", "1,234") is ambiguous, so both
readings are kept as candidates.
"""

from __future__ import annotations

import math
import re

from fda_cli.assertions.base import EvalContext, Verdict, register
from fda_cli.assertions.text import normalize
from fda_cli.references import scope_key
from fda_cli.suite.models import NumericScope, NumericSpec, ResolvedCase
from fda_cli.targets.base import AgentResponse

NUMBER_TOKEN = re.compile(r"(?<![\w.,])[-+−]?\d(?:[\d.,\u00a0\u202f']*\d)?")
_SPACES = str.maketrans("", "", "\u00a0\u202f'")


def _parse_token(token: str) -> list[float]:
    t = token.translate(_SPACES).replace("−", "-")
    sign = -1.0 if t.startswith("-") else 1.0
    t = t.lstrip("+-")
    has_dot, has_comma = "." in t, "," in t
    if has_dot and has_comma:
        decimal = "." if t.rfind(".") > t.rfind(",") else ","
        thousands = "," if decimal == "." else "."
        return [sign * float(t.replace(thousands, "").replace(decimal, "."))]
    sep = "." if has_dot else "," if has_comma else None
    if sep is None:
        return [sign * float(t)]
    parts = t.split(sep)
    if len(parts) > 2:  # repeated separator -> thousands
        if all(len(p) == 3 for p in parts[1:]):
            return [sign * float("".join(parts))]
        return []
    whole, frac = parts
    as_decimal = sign * float(f"{whole}.{frac}")
    if len(frac) == 3:  # ambiguous: 1.234 / 1,234
        return [sign * float(whole + frac), as_decimal]
    return [as_decimal]


def extract_numbers(text: str) -> list[float]:
    out: list[float] = []
    for match in NUMBER_TOKEN.finditer(text):
        out.extend(_parse_token(match.group(0)))
    return out


def within(actual: float, expected: float, abs_tol: float | None, rel_tol: float | None) -> bool:
    if abs_tol is None and rel_tol is None:
        return math.isclose(actual, expected, rel_tol=1e-9, abs_tol=1e-9)
    return math.isclose(actual, expected, rel_tol=rel_tol or 0.0, abs_tol=abs_tol or 0.0)


_BOUNDARY = re.compile(r"[\n;!?]+|\.(?=\s|$)")
_PERIOD = re.compile(r"(?<![\w.,])(?:q[1-4] \d{4}|\d{4}-(?:0[1-9]|1[0-2])|\d{4})(?![.,]\d|\w)")
_SCALE = re.compile(r"\s*(?:k|m|bn|billion|thousand|mill(?:on|ones|ions?|ard)|mil)\b")
_UNITS = {"eur": ("eur", "€"), "usd": ("usd", "us$")}
_AMOUNT = re.compile(r"[-+−]?\d(?:[\d.,\u00a0\u202f']*\d)?")


def _unit(text: str, amount: re.Match[str], unit: str) -> bool:
    before, after = text[: amount.start()].rstrip(), text[amount.end() :].lstrip()
    for alias in _UNITS.get(unit, (unit,)):
        if re.search(r"(?<!\w)" + re.escape(alias) + "$", before) or re.match(
            re.escape(alias) + r"(?!\w)", after
        ):
            return True
    return False


def _reading(token: str, scope: NumericScope) -> float | None:
    try:
        readings = _parse_token(token)
    except ValueError:
        return None
    if len(readings) == 1:
        return readings[0]
    if not readings or not scope.locale:
        return None
    decimal = "," if scope.locale == "es-ES" else "."
    return readings[1 if decimal in token else 0]


def _periods(text: str, scope: NumericScope, unit: str | None) -> list[re.Match[str]]:
    periods = []
    for match in _PERIOD.finditer(text):
        label = match.group()
        if len(label) == 4:
            if label != scope.period and not 1900 <= int(label) <= 2199:
                continue
            if label != scope.period and any(
                _unit(text, match, u) for u in ("eur", "usd", "%", unit) if u
            ):
                continue
        periods.append(match)
    return periods


def _statement(
    text: str, scope: NumericScope, unit: str | None
) -> tuple[str, float | None, str | None]:
    for label in [scope.metric, *(scope.filters or [])]:
        if label:
            text, count = re.subn(
                r"(?<!\w)" + re.escape(normalize(label.strip())) + r"(?!\w)", " ", text
            )
            if not count:
                return "scope_missing", None, None

    periods = _periods(text, scope, unit)
    if scope.period and scope.period.lower() not in {p.group() for p in periods}:
        return "scope_missing", None, None
    if len({p.group() for p in periods}) > 1:
        return "ambiguous_period", None, None
    for p in reversed(periods):
        text = text[: p.start()] + " " + text[p.end() :]

    amounts = list(_AMOUNT.finditer(text))
    if not amounts:
        return "value_missing", None, None
    if len(amounts) > 1:
        return "ambiguous_value", None, None
    amount = amounts[0]
    if unit and not _unit(text, amount, unit):
        if unit == "usd" and _unit(text, amount, "$"):
            return "ambiguous_unit", None, None
        return "unit_mismatch", None, None
    if _SCALE.match(text[amount.end() :]):
        return "ambiguous_scale", None, None
    value = _reading(amount.group(), scope)
    if value is None or not math.isfinite(value):
        return "ambiguous_format", None, None
    bound_unit = unit or next((u for u in ("eur", "usd", "%", "$") if _unit(text, amount, u)), None)
    return "bound", value, bound_unit


def _scoped(spec: NumericSpec, scope: NumericScope, answer: str, expected: float) -> Verdict:
    unit = normalize(scope.unit) if scope.unit else None
    unit = next((name for name, aliases in _UNITS.items() if unit in aliases), unit)
    # NFKD maps nonbreaking thousands separators to ordinary spaces.
    text = normalize(answer.replace("\u00a0", "'").replace("\u202f", "'"))
    observations = [_statement(line, scope, unit) for line in _BOUNDARY.split(text) if line]
    values = {(v, u) for _, v, u in observations if v is not None}
    reasons = {code for code, _, _ in observations}
    details = {"scope": scope.model_dump(exclude_none=True), "unit": unit}
    ambiguity = next((code for code, _, _ in observations if code.startswith("ambiguous")), None)
    if ambiguity or len(values) > 1:
        code = ambiguity or "ambiguous_value"
        return Verdict("numeric", "unclear", code, {**details, "reason_code": code})
    if not values:
        code = next(
            (r for r in ("unit_mismatch", "value_missing") if r in reasons), "scope_missing"
        )
        return Verdict("numeric", "fail", code, {**details, "reason_code": code})
    value, details["unit"] = values.pop()
    ok = within(value, expected, spec.abs_tol, spec.rel_tol)
    code = "matched" if ok else "value_mismatch"
    return Verdict(
        "numeric",
        "pass" if ok else "fail",
        code,
        {**details, "matched": value, "reason_code": code},
    )


@register("numeric")
def check_numeric(
    spec: NumericSpec, case: ResolvedCase, resp: AgentResponse, ctx: EvalContext
) -> Verdict:
    if spec.reference and spec.scope:
        evidence = ctx.references.get((spec.reference, scope_key(spec.scope)))
        if not evidence or evidence.amount is None:
            code = (evidence and evidence.reason) or "missing_approval"
            return Verdict(
                "numeric",
                "unclear",
                code,
                {"scope": spec.scope.model_dump(exclude_none=True), "reason_code": code},
            )
        return _scoped(spec, spec.scope, resp.text, float(evidence.amount))
    expected = spec.value
    assert expected is not None
    if spec.scope:
        return _scoped(spec, spec.scope, resp.text, expected)
    candidates = extract_numbers(resp.text)
    if not candidates:
        return Verdict("numeric", "fail", "no number found in the answer")
    pool = candidates[:1] if spec.pick == "first" else candidates
    closest = min(pool, key=lambda x: abs(x - expected))
    if any(within(c, expected, spec.abs_tol, spec.rel_tol) for c in pool):
        return Verdict("numeric", "pass", details={"matched": closest})
    return Verdict(
        "numeric",
        "fail",
        f"expected {expected}, closest number found {closest}",
        {"closest": closest, "found": len(candidates)},
    )
