"""Compare equivalent questions once per unordered pair, independently of R27."""

from __future__ import annotations

from collections import defaultdict
from itertools import combinations
from typing import TYPE_CHECKING, Any

from fda_cli.variant_evidence import compare_values

if TYPE_CHECKING:
    from fda_cli.results import CaseResult


KINDS = ("paraphrases", "translations")


def _unavailable(case: CaseResult) -> str | None:
    # A majority or any policy can pass even when individual attempts disagree.
    if case.status not in ("pass", "fail"):
        return "non_decisive"
    if not case.attempts or len(case.attempts) != case.repeat:
        return "incomplete"
    if any(a.status not in ("pass", "fail") for a in case.attempts):
        return "non_decisive"
    if case.unstable or any(a.status != case.status for a in case.attempts):
        return "unstable_verdict"
    return None


def _pair(left: CaseResult, right: CaseResult) -> dict[str, Any]:
    assert left.consistency and right.consistency
    a, b = (c["language"].split("-")[0].lower() for c in (left.consistency, right.consistency))
    reason = _unavailable(left) or _unavailable(right)
    if reason:
        verdict = value = "unavailable"
    else:
        verdict = "match" if left.status == right.status else "different"
        value, reason = compare_values(left, right)
    return {
        "left": left.id,
        "right": right.id,
        "kind": "paraphrases" if a == b else "translations",
        "verdict": verdict,
        "value": value,
        "reason": reason,
    }


def _counts(pairs: list[dict[str, Any]]) -> dict[str, Any]:
    """Keep distinct denominators for compared verdicts and extracted values."""
    counts: dict[str, Any] = {"total": len(pairs)}
    for metric in ("verdict", "value"):
        matches = sum(p[metric] == "match" for p in pairs)
        eligible = matches + sum(p[metric] == "different" for p in pairs)
        counts[metric] = {
            "matching": matches,
            "pairs": eligible,
            "rate": matches / eligible if eligible else None,
        }
    return counts


def variant_metrics(cases: list[CaseResult]) -> dict[str, Any] | None:
    groups: dict[tuple[str, str], list[CaseResult]] = defaultdict(list)
    for case in cases:
        if case.consistency:
            groups[case.agent, case.consistency["group"]].append(case)
    if not groups:
        return None

    totals: dict[str, list[dict[str, Any]]] = {kind: [] for kind in KINDS}
    summaries = []
    for (agent, name), members in sorted(groups.items()):
        members.sort(key=lambda c: c.id)
        pairs = [_pair(a, b) for a, b in combinations(members, 2)]
        group: dict[str, Any] = {
            "agent": agent,
            "group": name,
            "members": {c.id: c.consistency["language"] for c in members if c.consistency},
            "comparisons": pairs,
        }
        for kind in KINDS:
            selected = [p for p in pairs if p["kind"] == kind]
            group[kind] = _counts(selected)
            totals[kind].extend(selected)
        summaries.append(group)
    return {"groups": summaries, **{kind: _counts(pairs) for kind, pairs in totals.items()}}


def conflicts(group: dict[str, Any]) -> dict[str, list[str]]:
    """Map each disagreeing case ID to its peers without exposing private evidence."""
    peers: dict[str, list[str]] = defaultdict(list)
    for pair in group["comparisons"]:
        if "different" in (pair["verdict"], pair["value"]):
            peers[pair["left"]].append(pair["right"])
            peers[pair["right"]].append(pair["left"])
    return peers
