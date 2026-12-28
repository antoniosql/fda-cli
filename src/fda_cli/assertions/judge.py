"""`llm_judge` (R10). Prompt compatible with Microsoft's `critic_prompt`:
it must contain {query}, {expected_answer} and {actual_answer}.

Unparseable judge output -> "unclear" (like Microsoft's summary), never pass or fail.
"""

from __future__ import annotations

import re
from typing import Protocol

from fda_cli.assertions.base import EvalContext, Status, Verdict, judge_query, register
from fda_cli.config import JudgeConfig
from fda_cli.judges.client import JudgeClient
from fda_cli.suite.models import PLACEHOLDERS, JudgeSpec, ResolvedCase, validate_prompt
from fda_cli.targets.base import AgentResponse

_FIELD = re.compile("|".join(map(re.escape, PLACEHOLDERS)))

DEFAULT_PROMPT = (
    "You grade answers from a data agent.\n"
    "Question: {query}\n"
    "Expected answer: {expected_answer}\n"
    "Actual answer: {actual_answer}\n"
    "Is the actual answer equivalent to the expected answer? Same facts and figures count as "
    "equivalent even if wording, language, rounding to the shown precision or number format "
    "differ. Reply with one word: yes, no or unclear."
)


def parse_verdict(output: str) -> Status:
    verdict = output.strip().strip(".!*\"' ").lower()
    if verdict == "yes":
        return "pass"
    if verdict == "no":
        return "fail"
    return "unclear"


class Judge(Protocol):
    prompt: str
    model: str

    async def grade(
        self, *, query: str, expected: str, actual: str, prompt: str | None = None
    ) -> tuple[Status, str]: ...


class LLMJudge(JudgeClient):
    """Grade binary and refusal checks with the same model as the scoring adapters."""

    def __init__(
        self,
        config: JudgeConfig,
        *,
        prompt: str = DEFAULT_PROMPT,
        retries: int = 3,
        timeout_s: float = 120,
    ) -> None:
        validate_prompt(prompt)
        self.prompt = prompt
        super().__init__(config, retries=retries, timeout_s=timeout_s)

    async def grade(
        self, *, query: str, expected: str, actual: str, prompt: str | None = None
    ) -> tuple[Status, str]:
        template = prompt or self.prompt
        # Substitute only template fields. A user turn can itself contain braces.
        values = {"{query}": query, "{expected_answer}": expected, "{actual_answer}": actual}
        content = _FIELD.sub(lambda match: values[match[0]], template)
        output = await self.complete(content)
        return parse_verdict(output), output.strip()[:200]


@register("llm_judge")
async def check_judge(
    spec: JudgeSpec, case: ResolvedCase, resp: AgentResponse, ctx: EvalContext
) -> Verdict:
    if ctx.judge is None:
        return Verdict("llm_judge", "unclear", "no judge configured")
    status, reason = await ctx.judge.grade(
        query=judge_query(case), expected=spec.expected_answer, actual=resp.text, prompt=spec.prompt
    )
    return Verdict("llm_judge", status, reason)
