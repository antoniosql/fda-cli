"""R11. Match literal fragments within each supplied query independently."""

from __future__ import annotations

from fda_cli.assertions.base import EvalContext, Verdict, register
from fda_cli.normalization import normalize
from fda_cli.suite.models import QuerySpec, ResolvedCase
from fda_cli.targets.base import AgentResponse, Step

QUERY_REASONS = {
    "query_unavailable": "No usable generated query for this check.",
    "matched": "Required query fragments matched.",
    "missing_fragment": "Required query fragments did not match.",
    "forbidden_fragment": "Forbidden query fragments matched.",
    "forbidden_absent": "No forbidden query match.",
}


def _literal(text: str, case_sensitive: bool) -> str:
    return " ".join(normalize(text, case_sensitive).split())


def _queries(resp: AgentResponse, spec: QuerySpec) -> list[str]:
    # Validate the full trace first. Discarding a bad record could turn a
    # forbidden-fragment check into a false pass.
    if not isinstance(resp.steps, (tuple, list)):
        return []
    queries: dict[tuple[str | None, str], str] = {}
    for step in resp.steps:
        if not isinstance(step, Step) or not isinstance(step.kind, str) or not step.kind.strip():
            return []
        if step.kind != "query":
            continue
        if (
            not isinstance(step.content, str)
            or step.language not in (None, "sql", "dax", "kql")
            or (spec.language and step.language is None)
        ):
            return []
        text = _literal(step.content, spec.case_sensitive)
        if not text:
            return []
        if spec.language is None or step.language == spec.language:
            queries[step.language, step.content] = text
    return list(queries.values())


def _check(spec: QuerySpec, resp: AgentResponse, *, forbidden: bool) -> Verdict:
    kind = "query_not_contains" if forbidden else "query_contains"
    queries = _queries(resp, spec)
    if not queries:
        code = "query_unavailable"
        return Verdict(
            kind, "skipped", QUERY_REASONS[code], {"reason_code": code, "query_count": 0}
        )

    fragments = [_literal(value, spec.case_sensitive) for value in spec.values]
    matches = all if spec.mode == "all" else any
    found = any(matches(fragment in text for fragment in fragments) for text in queries)
    if forbidden:
        code = "forbidden_fragment" if found else "forbidden_absent"
    else:
        code = "matched" if found else "missing_fragment"
    return Verdict(
        kind,
        "fail" if found == forbidden else "pass",
        QUERY_REASONS[code],
        {"reason_code": code, "query_count": len(queries)},
    )


@register("query_contains")
def check_query_contains(
    spec: QuerySpec, case: ResolvedCase, resp: AgentResponse, ctx: EvalContext
) -> Verdict:
    return _check(spec, resp, forbidden=False)


@register("query_not_contains")
def check_query_not_contains(
    spec: QuerySpec, case: ResolvedCase, resp: AgentResponse, ctx: EvalContext
) -> Verdict:
    return _check(spec, resp, forbidden=True)
