"""Check author-declared equivalence before selecting variants to run (R44)."""

from __future__ import annotations

import re
from collections.abc import Iterator, Sequence

from fda_cli.normalization import label_key, normalize
from fda_cli.suite.models import (
    AssertionSpec,
    NumericRangeSpec,
    NumericScope,
    NumericSpec,
    PercentageChangeSpec,
    QuerySpec,
    RankingSpec,
    ResolvedCase,
    SetSpec,
    TableCellSpec,
    TextSpec,
)

# Use the same year range as R24 and avoid digits embedded in product codes.
_YEAR = re.compile(r"\b(?:19|20|21)[0-9]{2}\b")


def _unit(value: str | None) -> str | None:
    if not value:
        return None
    from fda_cli.assertions.numeric import UNITS

    unit = normalize(value)
    return next((name for name, aliases in UNITS.items() if unit in aliases), unit)


def _table_label(label: str, same_language: bool) -> object:
    if same_language or label.isdecimal():
        return label
    from fda_cli.assertions.numeric import CURRENCY_CODE

    # A translated header can carry the unit even when the cells contain bare numbers.
    units = re.findall(r"\b(?:eur|usd|" + CURRENCY_CODE + r")\b|us\$|[€$%]", label)
    return bool(label), _YEAR.findall(label), [_unit(u) for u in units]


def _scope(scope: NumericScope | None, same_language: bool, *, reference: bool = False) -> object:
    if scope is None:
        return None
    if reference:
        # R40 and R43 bind to the literal business scope, even across languages.
        from fda_cli.references import scope_key

        return scope_key(scope)
    filters = scope.filters or []
    return (
        scope.period,
        _unit(scope.unit),
        label_key(scope.metric) if same_language and scope.metric else bool(scope.metric),
        sorted(map(label_key, filters)) if same_language else len(filters),
    )


def _target(check: AssertionSpec, same_language: bool) -> object:
    """Keep translated wording independent of the quantities and rules being tested."""
    spec = check.params
    if isinstance(spec, NumericSpec):
        return (
            spec.value,
            spec.pick,
            spec.abs_tol,
            spec.rel_tol,
            spec.reference,
            _scope(spec.scope, same_language, reference=spec.reference is not None),
        )
    if isinstance(spec, NumericRangeSpec):
        return spec.min, spec.max, _scope(spec.scope, same_language)
    if isinstance(spec, PercentageChangeSpec):
        # R42 always binds a percent, even without an explicit unit or scope.
        scope = (
            spec.scope.model_copy(update={"unit": "%"}) if spec.scope else NumericScope(unit="%")
        )
        return spec.expected, spec.abs_tol, spec.rel_tol, _scope(scope, same_language)
    if isinstance(spec, TableCellSpec):
        keys = (label_key(spec.row), label_key(spec.column), label_key(spec.row_header or ""))
        labels = tuple(_table_label(k, same_language) for k in keys)
        return spec.value, spec.abs_tol, spec.rel_tol, _unit(spec.unit), labels
    if isinstance(spec, SetSpec):
        if not same_language:
            return len(spec.values), bool(spec.column)
        values = list(map(label_key, spec.values))
        if not isinstance(spec, RankingSpec):
            values.sort()
        return values, label_key(spec.column) if spec.column else None
    if isinstance(spec, TextSpec):
        return spec.mode, spec.case_sensitive
    if isinstance(spec, QuerySpec):
        return spec.language, spec.mode, spec.case_sensitive
    if check.llm_judge:
        return check.llm_judge.model
    if check.regex:
        return None
    return spec


def group_errors(cases: Sequence[ResolvedCase]) -> Iterator[tuple[int, str]]:
    """Yield the member index and a diagnostic that contains no private evidence."""
    if len(cases) < 2:
        yield 0, "a consistency group requires at least two distinct questions"
        return
    sequences: set[tuple[str, ...]] = set()
    languages: dict[str, ResolvedCase] = {}
    first = cases[0]
    kinds = [check.kind for check in first.expect]
    for i, case in enumerate(cases):
        sequence = tuple(" ".join(q.casefold().split()) for q in case.questions)
        if not all(sequence) or sequence in sequences:
            yield i, "expected distinct nonblank questions in the consistency group"
        sequences.add(sequence)
        if (
            case.consistency is None
            or first.consistency is None
            or case.consistency.group != first.consistency.group
            or case.agent != first.agent
        ):
            yield i, "expected a common agent and consistency group"
            continue
        if case.source != first.source or case.policy != first.policy:
            yield i, "source and policy must match within a consistency group"
        elif [check.kind for check in case.expect] != kinds:
            yield i, "expect must use the same check kinds in the same order"
        else:
            # Compare labels with the first member in the same primary language.
            language = case.consistency.language.partition("-")[0].lower()
            same_language = language in languages
            peer = languages.get(language, first)
            languages.setdefault(language, case)
            if not i:
                continue
            for j, (left, right) in enumerate(zip(peer.expect, case.expect, strict=True)):
                if _target(left, same_language) != _target(right, same_language):
                    yield i, f"expect.{j}.{left.kind} is incompatible with the consistency group"


def group_error(cases: Sequence[ResolvedCase]) -> str | None:
    """Return the first issue for a proposed benchmark pair."""
    return next((error for _, error in group_errors(cases)), None)
