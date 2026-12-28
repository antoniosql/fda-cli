"""Assertion registry and evaluation (openspec capability `evaluation`)."""

from __future__ import annotations

import asyncio
import inspect
import json
import time
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING, Any, Literal

from fda_cli.judge_usage import ModelUsage, current_usage
from fda_cli.suite.models import AnalyticalSpec, ResolvedCase, ScoreSpec
from fda_cli.targets.base import AgentResponse

if TYPE_CHECKING:
    from fda_cli.assertions.judge import Judge
    from fda_cli.assertions.scored import Scorer
    from fda_cli.judges.factual import Rates
    from fda_cli.references import Selections

Status = Literal["pass", "fail", "unclear", "skipped"]


@dataclass(frozen=True)
class Verdict:
    kind: str
    status: Status
    reason: str = ""
    details: Mapping[str, Any] = field(default_factory=dict)


def analytical_verdict(kind: str, code: str, **details: object) -> Verdict:
    """Keep R42 reason codes independent of the private parsed evidence."""
    status: Status = "pass" if code == "matched" else "fail"
    if code.startswith("ambiguous_"):
        status = "unclear"
    return Verdict(kind, status, code, {"reason_code": code, **details})


@dataclass
class EvalContext:
    judge: Judge | None = None
    scorers: dict[str, Scorer] = field(default_factory=dict)
    usage: ModelUsage = field(default_factory=ModelUsage)
    factual_rates: Rates | None = None
    limit: asyncio.Semaphore = field(default_factory=lambda: asyncio.Semaphore(2))
    references: Selections = field(default_factory=dict)

    @property
    def judge_calls(self) -> int:
        return self.usage.calls


Checker = Callable[[Any, ResolvedCase, AgentResponse, EvalContext], Verdict | Awaitable[Verdict]]

REGISTRY: dict[str, Checker] = {}


def judge_query(case: ResolvedCase) -> str:
    """Resolve follow-up wording using only authored questions, never prior replies."""
    if not case.turns:
        return case.question
    return json.dumps(
        {"prior_questions": case.turns, "question": case.question}, ensure_ascii=False
    )


def register(kind: str) -> Callable[[Checker], Checker]:
    def deco(fn: Checker) -> Checker:
        if kind in REGISTRY:
            raise ValueError(f"assertion '{kind}' is already registered")
        REGISTRY[kind] = fn
        return fn

    return deco


async def evaluate(case: ResolvedCase, resp: AgentResponse, ctx: EvalContext) -> list[Verdict]:
    # The runner shares ctx across concurrent attempts. Only a calibration record
    # supplies an existing cache when evaluating its checks one at a time.
    if ctx.factual_rates is None:
        ctx = replace(ctx, factual_rates={})
    verdicts: dict[int, Verdict] = {}
    # Resolve synchronous checks first, preserving declaration order in the result.
    order = sorted(
        enumerate(case.expect),
        key=lambda pair: inspect.iscoroutinefunction(REGISTRY.get(pair[1].kind)),
    )
    for index, spec in order:
        checker = REGISTRY.get(spec.kind)
        if checker is None:
            verdicts[index] = Verdict(spec.kind, "skipped", "no checker registered")
            continue
        out = checker(spec.params, case, resp, ctx)
        if not inspect.isawaitable(out):
            if isinstance(spec.params, AnalyticalSpec) or (spec.numeric and spec.numeric.scope):
                out = replace(out, details={**out.details, "index": index})
            verdicts[index] = out
            continue
        async with ctx.limit:
            usage = ModelUsage()
            token = current_usage.set(usage)
            start = time.perf_counter()
            try:
                v = await out
                if (
                    not usage.calls
                    and ctx.judge
                    and (spec.llm_judge or v.details.get("by") == "judge")
                ):
                    usage.add(1, None)
            finally:
                current_usage.reset(token)
                ctx.usage.add(usage.calls, usage.tokens)
        if isinstance(spec.params, ScoreSpec) or usage.calls:
            v = replace(
                v,
                details={
                    **v.details,
                    "index": index,
                    "judge_calls": usage.calls,
                    "tokens": usage.tokens,
                    "elapsed_s": round(time.perf_counter() - start, 6),
                },
            )
        verdicts[index] = v
    return [verdicts[i] for i in range(len(case.expect))]


def combine(verdicts: list[Verdict]) -> Status:
    """A case attempt passes only if every assertion passes (skipped ones are ignored)."""
    statuses = {v.status for v in verdicts}
    if "fail" in statuses:
        return "fail"
    if "unclear" in statuses:
        return "unclear"
    if "pass" in statuses:
        return "pass"
    return "skipped"
