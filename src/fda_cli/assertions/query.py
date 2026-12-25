"""`query_contains` / `query_not_contains` on the generated query (R11, v0.2).

Skipped with a reason when the execution mode does not expose the generated query.
"""

from __future__ import annotations

from fda_cli.assertions.base import EvalContext, Verdict, register
from fda_cli.assertions.text import normalize
from fda_cli.suite.models import ResolvedCase, TextSpec
from fda_cli.targets.base import AgentResponse


def _queries(resp: AgentResponse) -> str | None:
    if resp.steps is None:
        return None
    return "\n".join(s.content for s in resp.steps if s.kind == "query")


@register("query_contains")
def check_query_contains(
    spec: TextSpec, case: ResolvedCase, resp: AgentResponse, ctx: EvalContext
) -> Verdict:
    text = _queries(resp)
    if text is None:
        return Verdict("query_contains", "skipped", "generated query not available in this mode")
    hay = normalize(text, spec.case_sensitive)
    found = [normalize(v, spec.case_sensitive) in hay for v in spec.values]
    ok = all(found) if spec.mode == "all" else any(found)
    return Verdict("query_contains", "pass" if ok else "fail")


@register("query_not_contains")
def check_query_not_contains(
    spec: TextSpec, case: ResolvedCase, resp: AgentResponse, ctx: EvalContext
) -> Verdict:
    text = _queries(resp)
    if text is None:
        return Verdict(
            "query_not_contains", "skipped", "generated query not available in this mode"
        )
    hay = normalize(text, spec.case_sensitive)
    present = [v for v in spec.values if normalize(v, spec.case_sensitive) in hay]
    if present:
        return Verdict("query_not_contains", "fail", f"present: {present}")
    return Verdict("query_not_contains", "pass")
