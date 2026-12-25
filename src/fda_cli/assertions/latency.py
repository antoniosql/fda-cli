"""`max_latency_s`: the answer arrives within the limit (R9)."""

from __future__ import annotations

from fda_cli.assertions.base import EvalContext, Verdict, register
from fda_cli.suite.models import ResolvedCase
from fda_cli.targets.base import AgentResponse


@register("max_latency_s")
def check_latency(
    limit: float, case: ResolvedCase, resp: AgentResponse, ctx: EvalContext
) -> Verdict:
    if resp.latency_s <= limit:
        return Verdict("max_latency_s", "pass", details={"latency_s": round(resp.latency_s, 2)})
    return Verdict(
        "max_latency_s",
        "fail",
        f"{resp.latency_s:.1f}s > {limit}s",
        {"latency_s": round(resp.latency_s, 2)},
    )
