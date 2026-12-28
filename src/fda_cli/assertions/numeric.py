"""`numeric`: some number in the answer is within tolerance of the expected value (R9).

Numbers are normalised for es-ES ("19.968.887,95") and en-US ("19,968,887.95"). A token with a
single separator followed by exactly three digits ("1.234", "1,234") is ambiguous, so both
readings are kept as candidates.
"""

from __future__ import annotations

import math
import re
from decimal import Decimal
from typing import Literal

from fda_cli.assertions.base import EvalContext, Verdict, register
from fda_cli.assertions.text import normalize
from fda_cli.references import scope_key
from fda_cli.suite.models import NumericScope, NumericSpec, ResolvedCase
from fda_cli.targets.base import AgentResponse

NUMBER_TOKEN = re.compile(r"(?<![\w.,])[-+−]?\d(?:[\d.,\u00a0\u202f']*\d)?")
_SPACES = str.maketrans("", "", "\u00a0\u202f'")


def _readings(token: str) -> list[str]:
    """Keep normalised digits exact until the evaluator selects the numeric type."""
    t = token.translate(_SPACES).replace("−", "-")
    sign = "-" if t.startswith("-") else ""
    t = t.lstrip("+-")
    has_dot, has_comma = "." in t, "," in t
    if has_dot and has_comma:
        decimal = "." if t.rfind(".") > t.rfind(",") else ","
        thousands = "," if decimal == "." else "."
        return [sign + t.replace(thousands, "").replace(decimal, ".")]
    sep = "." if has_dot else "," if has_comma else None
    if sep is None:
        return [sign + t]
    parts = t.split(sep)
    if len(parts) > 2:  # repeated separator -> thousands
        if all(len(p) == 3 for p in parts[1:]):
            return [sign + "".join(parts)]
        return []
    whole, frac = parts
    as_decimal = f"{sign}{whole}.{frac}"
    if len(frac) == 3:  # ambiguous: 1.234 / 1,234
        return [sign + whole + frac, as_decimal]
    return [as_decimal]


def extract_numbers(text: str) -> list[float]:
    out: list[float] = []
    for match in NUMBER_TOKEN.finditer(text):
        out.extend(map(float, _readings(match.group(0))))
    return out


def within(
    actual: float | Decimal,
    expected: float | Decimal,
    abs_tol: float | None,
    rel_tol: float | None,
) -> bool:
    if isinstance(actual, Decimal) or isinstance(expected, Decimal):
        return analytical_within(actual, expected, abs_tol, rel_tol)
    if abs_tol is None and rel_tol is None:
        return math.isclose(actual, expected, rel_tol=1e-9, abs_tol=1e-9)
    return math.isclose(actual, expected, rel_tol=rel_tol or 0.0, abs_tol=abs_tol or 0.0)


def analytical_within(
    actual: float | Decimal,
    expected: float | Decimal,
    abs_tol: float | None,
    rel_tol: float | None,
) -> bool:
    """Apply R9's tolerance rule without losing exact decimal boundaries."""
    if abs_tol is None and rel_tol is None:
        abs_tol = rel_tol = 1e-9
    a, b = Decimal(str(actual)), Decimal(str(expected))
    if not abs_tol and not rel_tol:
        return a == b
    margin = max(Decimal(str(abs_tol or 0)), Decimal(str(rel_tol or 0)) * max(abs(a), abs(b)))
    return abs(a - b) <= margin


_BOUNDARY = re.compile(r"[\n;!?]+|\.(?=\s|$)")
_PERIOD = re.compile(r"(?<![\w.,])(?:q[1-4] \d{4}|\d{4}-(?:0[1-9]|1[0-2])|\d{4})(?![.,]\d|\w)")
_SCALE = re.compile(r"\s*(?:k|m|bn|billion|thousand|mill(?:on|ones|ions?|ard)|mil)\b")
UNITS = {"eur": ("eur", "€"), "usd": ("usd", "us$")}
# Retain common currency codes in the evidence even without a required unit.
CURRENCY_CODE = r"(?:aud|brl|cad|chf|clp|cny|cop|dkk|gbp|hkd|inr|jpy|mxn|nok|nzd|pln|sek|sgd|zar)"
_CURRENCY_BEFORE = re.compile(r"(?<!\w)" + CURRENCY_CODE + r"\s*$")
_CURRENCY_AFTER = re.compile(r"\s*(" + CURRENCY_CODE + r")(?!\w)")
AMOUNT = re.compile(r"[-+−]?\d(?:[\d.,\u00a0\u202f']*\d)?")
_NUMBER_FORMAT = re.compile(
    r"[-+−]?(?:\d+(?:[.,]\d+)?|\d{1,3}(?:,\d{3})+(?:\.\d+)?|"
    r"\d{1,3}(?:\.\d{3})+(?:,\d+)?|\d{1,3}(?:['\u00a0\u202f]\d{3})+(?:[.,]\d+)?)"
)


def _unit(text: str, amount: re.Match[str], unit: str) -> bool:
    before, after = text[: amount.start()].rstrip(), text[amount.end() :].lstrip()
    for alias in UNITS.get(unit, (unit,)):
        if re.search(r"(?<!\w)" + re.escape(alias) + "$", before) or re.match(
            re.escape(alias) + r"(?!\w)", after
        ):
            return True
    return False


def _digits(token: str, locale: str | None, *, strict: bool = True) -> str | None:
    """Disambiguate by locale without choosing by proximity to an expectation."""
    if strict and not _NUMBER_FORMAT.fullmatch(token):
        return None
    readings = _readings(token)
    if len(readings) == 1:
        return readings[0]
    if readings and locale:
        decimal = "," if locale == "es-ES" else "."
        return readings[1 if decimal in token else 0]
    return None


def read_number(token: str, locale: str | None, *, strict: bool = True) -> Decimal | None:
    digits = _digits(token, locale, strict=strict)
    if digits is None:
        return None
    try:
        value = float(digits)
    except ValueError:
        return None
    return Decimal(digits) if math.isfinite(value) else None


def observed_number(value: Decimal | None) -> str | float | None:
    """Preserve exact private readings when two different amounts round to one float."""
    if value is None:
        return None
    number = float(value)
    if Decimal(str(number)) == value:
        return number
    digits = format(value, "f")
    return digits.rstrip("0").rstrip(".") if "." in digits else digits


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


def _strip_labels(text: str, scope: NumericScope, unit: str | None) -> tuple[str, str | None]:
    for label in [scope.metric, *(scope.filters or [])]:
        if label:
            text, count = re.subn(
                r"(?<!\w)" + re.escape(normalize(label.strip())) + r"(?!\w)", " ", text
            )
            if not count:
                return text, "scope_missing"

    periods = _periods(text, scope, unit)
    if scope.period and scope.period.lower() not in {p.group() for p in periods}:
        return text, "scope_missing"
    if len({p.group() for p in periods}) > 1:
        return text, "ambiguous_period"
    for p in reversed(periods):
        text = text[: p.start()] + " " + text[p.end() :]

    return text, None


_DECREASE = re.compile(
    r"\b(?:fell|down|drop(?:ped)?|decreas(?:e|ed)|declin(?:e|ed)|"
    r"cayo|cayeron|caida|bajo|bajaron|bajada|descenso|descendio|disminuyo|disminuyeron|"
    r"disminucion|reduccion|decrecio)\b"
)
_INCREASE = re.compile(
    r"\b(?:rose|up|grew|increas(?:e|ed)|gain(?:ed)?|subio|subieron|subida|"
    r"aumento|aumentaron|incremento|crecio|crecieron)\b"
)


def _signed_change(text: str, token: str, value: Decimal) -> Decimal | None:
    if re.search(r"\b(?:not|no|never|nunca|\w+n['’]t)\b", text):
        return None
    down, up = _DECREASE.search(text), _INCREASE.search(text)
    if (down and up) or (down and token.startswith("+")) or (up and token.startswith(("-", "−"))):
        return None
    return value.copy_abs().copy_negate() if down else value


Reading = tuple[str, Decimal | None, str | None]
ReadingMode = Literal["numeric", "numeric_range", "percentage_change", "query"]


def _uncertain_amount(text: str, amount: re.Match[str], unit: str | None) -> bool:
    before, after = text[: amount.start()], text[amount.end() :]
    if re.search(
        r"[.,+−-]$|(?:[<>≤≥]=?|\b(?:under|over|above|below|at least|at most|"
        r"more than|less than|mas de|menos de|al menos|como maximo))\s*(?:eur|usd|us\$|€|\$)?\s*$",
        before,
    ):
        return True
    aliases = UNITS.get(unit, (unit,)) if unit else ()
    if re.search(r"\w$", before) and not any(before.endswith(a) for a in aliases):
        return True
    return bool(re.match(r"\w", after)) and not any(after.startswith(a) for a in aliases)


def normalize_amounts(text: str) -> str:
    """Protect grouping spaces and keep leading currency signs with the number."""
    text = normalize(re.sub(r"(?<=\d)[\u00a0\u202f](?=\d)", "'", text))
    text = re.sub(r"([-+−])\s*(usd|eur|us\$|€|\$)\s*(?=\d)", r"\2\1", text)
    return re.sub(r"([-+−])\s+(?=\d)", r"\1", text)


def _statement(
    text: str, scope: NumericScope | None, unit: str | None, mode: ReadingMode
) -> Reading:
    original = text
    if scope:
        text, problem = _strip_labels(text, scope, unit)
        if problem:
            return problem, None, None
    if mode == "percentage_change" and re.search(
        r"%\s*(?:(?:percentage\s+)?points?|puntos?|pp)\b", text
    ):
        return "unit_mismatch", None, None
    amounts = list(AMOUNT.finditer(text))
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
    bound_unit = unit or next((u for u in ("eur", "usd", "%", "$") if _unit(text, amount, u)), None)
    if mode != "numeric" and _uncertain_amount(text, amount, bound_unit):
        return "ambiguous_format", None, None
    if not bound_unit:
        if prefix := _CURRENCY_BEFORE.search(text[: amount.start()]):
            bound_unit = prefix.group().strip()
        elif suffix := _CURRENCY_AFTER.match(text[amount.end() :]):
            bound_unit = suffix.group(1)
    locale = scope.locale if scope else None
    if mode == "query":
        digits = _digits(amount.group(), locale)
        if digits is None:
            return "ambiguous_format", None, None
        return "bound", Decimal(digits), bound_unit
    value = read_number(amount.group(), locale, strict=mode != "numeric")
    if value is None:
        return "ambiguous_format", None, None
    if mode == "percentage_change":
        value = _signed_change(original, amount.group(), value)
        if value is None:
            return "ambiguous_direction", None, None
    return "bound", value, bound_unit


def read_amount(
    answer: str, scope: NumericScope | None, *, mode: ReadingMode = "numeric"
) -> Reading:
    """Resolve the evidence before applying a target, a range or a change threshold."""
    unit = normalize(scope.unit) if scope and scope.unit else None
    unit = next((name for name, aliases in UNITS.items() if unit in aliases), unit)
    if mode == "numeric":
        # Preserve the original R24 handling of nonbreaking spaces.
        text = normalize(answer.replace("\u00a0", "'").replace("\u202f", "'"))
    else:
        text = normalize_amounts(answer)
    observations = [_statement(line, scope, unit, mode) for line in _BOUNDARY.split(text) if line]
    values = {(v, u) for _, v, u in observations if v is not None}
    reasons = {code for code, _, _ in observations}
    ambiguity = next((code for code, _, _ in observations if code.startswith("ambiguous")), None)
    if ambiguity or len(values) > 1:
        return ambiguity or "ambiguous_value", None, unit
    if not values:
        code = next(
            (r for r in ("unit_mismatch", "value_missing") if r in reasons), "scope_missing"
        )
        return code, None, unit
    value, bound_unit = values.pop()
    return "bound", value, bound_unit


def _scoped(
    spec: NumericSpec, scope: NumericScope, answer: str, expected: float | Decimal
) -> Verdict:
    mode: ReadingMode = "query" if isinstance(expected, Decimal) else "numeric"
    code, value, unit = read_amount(answer, scope, mode=mode)
    details = {"scope": scope.model_dump(exclude_none=True), "unit": unit}
    if value is None:
        return Verdict(
            "numeric",
            "unclear" if code.startswith("ambiguous") else "fail",
            code,
            {**details, "reason_code": code},
        )
    # Keep R9's float tolerance semantics for static checks and R43's decimal
    # semantics for live queries. R44 needs the unrounded observation for both.
    actual = value if mode == "query" else float(value)
    ok = within(actual, expected, spec.abs_tol, spec.rel_tol)
    code = "matched" if ok else "value_mismatch"
    return Verdict(
        "numeric",
        "pass" if ok else "fail",
        code,
        {**details, "matched": observed_number(value), "reason_code": code},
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
        return _scoped(spec, spec.scope, resp.text, evidence.number)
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
