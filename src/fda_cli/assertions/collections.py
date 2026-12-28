"""Compare whole labels from one explicit list or table column (R42)."""

from __future__ import annotations

import csv
import json
import re

from fda_cli.assertions.base import EvalContext, Verdict, analytical_verdict, register
from fda_cli.assertions.tables import column_values
from fda_cli.normalization import label_key
from fda_cli.suite.models import RankingSpec, ResolvedCase, SetSpec
from fda_cli.targets.base import AgentResponse

_ITEM = re.compile(r"^(?:([0-9]+)[.)]|[-+*•])(?:\s+|$)(.*)$")


def _array(text: str) -> tuple[list[str], str | None]:
    try:
        items = json.loads(text)
        if isinstance(items, list) and all(isinstance(item, str) for item in items):
            # JSON escapes can introduce unpaired surrogates into otherwise valid UTF-8.
            for item in items:
                item.encode("utf-8")
            return items, None
    except (ValueError, RecursionError):
        pass
    return [], "invalid_list"


def _list_values(text: str) -> tuple[list[str], str | None]:
    text = text.strip()
    if not text:
        return [], "list_missing"
    if text.startswith("[") and text.endswith("]"):
        values, error = _array(text)
        if not error or "\n" not in text:
            return values, error

    # Identify all plausible blocks before comparing any labels to the expectation.
    lines = [line.strip() for line in text.splitlines()]
    entries: list[re.Match[str]] = []
    inline: str | None = None
    last = -1
    for i, line in enumerate(lines):
        if item := _ITEM.match(line):
            if inline or (entries and i != last + 1):
                return [], "ambiguous_lists"
            entries.append(item)
            last = i
        elif line.startswith("[") or "," in line:
            if inline or entries:
                return [], "ambiguous_lists"
            inline = line
    if entries:
        labels = [m[2].strip() for m in entries]
        if any(m[1] for m in entries) and any(
            m[1] != str(i) for i, m in enumerate(entries, start=1)
        ):
            return labels, "invalid_ranks"
        return labels, None
    if not inline and len(lines) != 1:
        return [], "list_missing"
    line = inline or lines[0]
    if line.startswith("["):
        return _array(line)
    try:
        return next(csv.reader([line], skipinitialspace=True, strict=True)), None
    except csv.Error:
        return [], "invalid_list"


@register("ranking")
@register("set")
def check_collection(
    spec: SetSpec, case: ResolvedCase, resp: AgentResponse, ctx: EvalContext
) -> Verdict:
    ordered = isinstance(spec, RankingSpec)
    kind = "ranking" if ordered else "set"
    if spec.column:
        values, reason = column_values(resp.text, spec.column)
    else:
        values, reason = _list_values(resp.text)
    if reason is None:
        actual = [label_key(item) for item in values]
        expected = [label_key(item) for item in spec.values]
        if not all(actual):
            reason = "empty_label"
        elif len(set(actual)) != len(actual):
            reason = "duplicate_label"
        elif set(actual) != set(expected):
            reason = "members_mismatch"
        elif ordered and actual != expected:
            reason = "order_mismatch"
    return analytical_verdict(kind, reason or "matched", values=values)
