"""`llm_judge` (R10). Prompt compatible with Microsoft's `critic_prompt`:
it must contain {query}, {expected_answer} and {actual_answer}.

Unparseable judge output -> "unclear" (like Microsoft's summary), never pass or fail.
"""

from __future__ import annotations

from typing import Protocol

from fda_cli.assertions.base import EvalContext, Status, Verdict, register
from fda_cli.config import JudgeConfig
from fda_cli.judges.client import JudgeClient
from fda_cli.suite.models import JudgeSpec, ResolvedCase
from fda_cli.targets.base import AgentResponse

PLACEHOLDERS = ("{query}", "{expected_answer}", "{actual_answer}")

DEFAULT_PROMPT = (
    "You grade answers from a data agent.\n"
    "Question: {query}\n"
    "Expected answer: {expected_answer}\n"
    "Actual answer: {actual_answer}\n"
    "Is the actual answer equivalent to the expected answer? Same facts and figures count as "
    "equivalent even if wording, language, rounding to the shown precision or number format "
    "differ. Reply with one word: yes, no or unclear."
)


def validate_prompt(prompt: str) -> None:
    missing = [p for p in PLACEHOLDERS if p not in prompt]
    if missing:
        raise ValueError(f"judge prompt is missing placeholders: {', '.join(missing)}")


def parse_verdict(output: str) -> Status:
    words = output.strip().strip(".!*\"' ").lower().split()
    first = words[0] if words else ""
    if first == "yes":
        return "pass"
    if first == "no":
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
        content = (
            template.replace("{query}", query)
            .replace("{expected_answer}", expected)
            .replace("{actual_answer}", actual)
        )
        output = await self.complete(content)
        return parse_verdict(output), output.strip()[:200]


@register("llm_judge")
async def check_judge(
    spec: JudgeSpec, case: ResolvedCase, resp: AgentResponse, ctx: EvalContext
) -> Verdict:
    if ctx.judge is None:
        return Verdict("llm_judge", "unclear", "no judge configured")
    if spec.prompt:
        validate_prompt(spec.prompt)
    status, reason = await ctx.judge.grade(
        query=case.question, expected=spec.expected_answer, actual=resp.text, prompt=spec.prompt
    )
    return Verdict("llm_judge", status, reason)
