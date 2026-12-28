"""Bind analytical checks to explicit Markdown table headers (R42)."""

from __future__ import annotations

import re
from collections.abc import Iterator
from decimal import Decimal

from fda_cli.assertions.base import EvalContext, Verdict, analytical_verdict, register
from fda_cli.assertions.numeric import (
    AMOUNT,
    UNITS,
    analytical_within,
    normalize_amounts,
    observed_number,
    read_number,
)
from fda_cli.normalization import label_key, normalize
from fda_cli.suite.models import ResolvedCase, TableCellSpec
from fda_cli.targets.base import AgentResponse


def _cells(line: str) -> list[str]:
    parts = re.split(r"(?<!\\)\|", line.strip())
    if len(parts) < 2:
        return []
    if not parts[0]:
        parts.pop(0)
    if not parts[-1]:
        parts.pop()
    return [cell.strip().replace(r"\|", "|") for cell in parts]


def _delimiter(cells: list[str]) -> bool:
    return bool(cells) and all(re.fullmatch(r":?-+:?", cell) for cell in cells)


def _tables(text: str) -> Iterator[tuple[list[str], list[list[str]]]]:
    lines = [_cells(line) for line in text.splitlines()]
    # Keep the delimiter row for width validation, but never treat it as data.
    i = 0
    while i + 1 < len(lines):
        headers, delimiter = lines[i], lines[i + 1]
        if not headers or not _delimiter(delimiter):
            i += 1
            continue
        start = i + 1
        i += 2
        while i < len(lines) and lines[i]:
            i += 1
        yield [label_key(h) for h in headers], lines[start:i]


def _select(
    text: str, column: str, *, row: str | None = None, row_header: str | None = None
) -> tuple[list[str], str | None]:
    """Select by labels alone, before reading or comparing any numeric amount."""
    selected: list[str] | None = None
    missing = "column_missing"
    for headers, body in _tables(text):
        if column not in headers or (row_header and row_header not in headers):
            continue
        if headers.count(column) > 1 or (row and headers.count(row_header or headers[0]) > 1):
            return [], "ambiguous_column"
        if any(len(cells) != len(headers) for cells in body):
            return [], "ambiguous_width"
        col = headers.index(column)
        rows = body[1:]
        # A second separator without a break could turn the preceding data
        # row into a header. Never silently discard a possible duplicate.
        extra_separator = any(_delimiter(cells) for cells in rows)
        if row is not None:
            key = headers.index(row_header) if row_header else 0
            if col == key:
                continue
            rows = [cells for cells in rows if label_key(cells[key]) == row]
            if len(rows) > 1:
                return [], "ambiguous_row"
        if extra_separator:
            return [], "ambiguous_table"
        if row is not None and not rows:
            missing = "row_missing"
            continue
        if selected is not None:
            return [], "ambiguous_table"
        selected = [cells[col] for cells in rows]
    if selected is None:
        return [], missing
    return (selected, None) if selected else ([], "row_missing")


def column_values(text: str, column: str) -> tuple[list[str], str | None]:
    """Read an entire named column in table order for rankings and sets."""
    return _select(text, label_key(column))


def _amount(cell: str, spec: TableCellSpec) -> tuple[Decimal | None, str | None, str | None]:
    text = label_key(normalize_amounts(cell))
    amounts = list(AMOUNT.finditer(text))
    if not amounts:
        return None, None, "value_missing"
    if len(amounts) > 1:
        return None, None, "ambiguous_value"
    token = amounts[0]
    prefix, suffix = text[: token.start()].strip(), text[token.end() :].strip()
    if prefix and suffix:
        return None, None, "ambiguous_format"
    unit = prefix or suffix
    if spec.unit:
        expected = normalize(spec.unit)
        aliases = next((a for a in UNITS.values() if expected in a), (expected,))
        if unit == "$" and "usd" in aliases:
            return None, None, "ambiguous_unit"
        if unit not in aliases:
            return None, None, "unit_mismatch"
    elif unit and unit not in ("%", "$") and not any(unit in a for a in UNITS.values()):
        return None, None, "ambiguous_format"
    amount = read_number(token.group(), spec.locale)
    if amount is None:
        return None, None, "ambiguous_format"
    observed = next((name for name, aliases in UNITS.items() if unit in aliases), unit or None)
    return amount, observed, None


@register("table_cell")
def check_table_cell(
    spec: TableCellSpec, case: ResolvedCase, resp: AgentResponse, ctx: EvalContext
) -> Verdict:
    cells, reason = _select(
        resp.text,
        label_key(spec.column),
        row=label_key(spec.row),
        row_header=label_key(spec.row_header) if spec.row_header else None,
    )
    if reason:
        return analytical_verdict("table_cell", reason)
    value, unit, reason = _amount(cells[0], spec)
    if reason:
        return analytical_verdict("table_cell", reason, cell=cells[0])
    assert value is not None
    ok = analytical_within(float(value), spec.value, spec.abs_tol, spec.rel_tol)
    return analytical_verdict(
        "table_cell",
        "matched" if ok else "value_mismatch",
        matched=observed_number(value),
        unit=unit,
        cell=cells[0],
    )
