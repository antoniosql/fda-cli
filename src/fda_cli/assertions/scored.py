"""Built-in scored assertions (R25 and R26)."""

from __future__ import annotations

import math
from collections.abc import Iterable
from typing import Any, Protocol

from fda_cli.assertions.base import EvalContext, Verdict, judge_query, register
from fda_cli.config import ConfigError
from fda_cli.judge_usage import InvalidJudgement, JudgeFailure
from fda_cli.judges.client import JudgeClient
from fda_cli.judges.factual import FactualScorer
from fda_cli.judges.geval import GEvalScorer
from fda_cli.suite.models import FactualSpec, GEvalSpec, ResolvedCase
from fda_cli.targets.base import AgentResponse


class Scorer(Protocol):
    settings: dict[str, Any]

    async def score(self, query: str, actual: str, expected: str) -> tuple[float, str]: ...


def prepare_scorers(cases: Iterable[ResolvedCase], judge: JudgeClient | None) -> dict[str, Scorer]:
    scorers: dict[str, Scorer] = {}
    for case in cases:
        for assertion in case.expect:
            spec = assertion.params
            if not isinstance(spec, (GEvalSpec, FactualSpec)) or spec.metric_id in scorers:
                continue
            if judge is None:
                raise ConfigError(f"{assertion.kind} requires judge.endpoint and judge.model")
            scorers[spec.metric_id] = (
                GEvalScorer(judge, spec.rubric)
                if isinstance(spec, GEvalSpec)
                else FactualScorer(judge, spec.mode)
            )
    return scorers


@register("geval")
@register("factual_correctness")
async def check_score(
    spec: GEvalSpec | FactualSpec, case: ResolvedCase, resp: AgentResponse, ctx: EvalContext
) -> Verdict:
    metric_id = spec.metric_id
    kind = metric_id.split(".")[0]
    scorer = ctx.scorers[metric_id]
    details = {
        **scorer.settings,
        "metric_id": metric_id,
        "threshold": spec.threshold,
        "score": None,
    }
    if not resp.text.strip():
        return Verdict(kind, "fail", "empty_answer", {**details, "reason_code": "empty_answer"})
    try:
        evidence = (judge_query(case), resp.text, case.expected_answer or "")
        if isinstance(scorer, FactualScorer):
            score, explanation = await scorer.score(*evidence, rates=ctx.factual_rates)
        else:
            score, explanation = await scorer.score(*evidence)
        if (
            isinstance(score, bool)
            or not isinstance(score, (float, int))
            or not math.isfinite(score)
            or not 0 <= score <= 1
        ):
            raise InvalidJudgement
    except InvalidJudgement:
        return Verdict(
            kind, "unclear", "invalid_score", {**details, "reason_code": "invalid_score"}
        )
    except JudgeFailure:
        raise
    except Exception:
        raise JudgeFailure(f"{kind} evaluator failed") from None
    passed = score >= spec.threshold
    code = "threshold_met" if passed else "below_threshold"
    return Verdict(
        kind,
        "pass" if passed else "fail",
        explanation[:200] or code,
        {**details, "score": score, "reason_code": code},
    )
