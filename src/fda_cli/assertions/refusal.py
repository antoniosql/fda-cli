"""`refusal`: the agent declines (or not) to answer (R9).

English patterns decide first. When `refusal: true` finds no pattern and a judge is
configured, the judge decides.
"""

from __future__ import annotations

import re

from fda_cli.assertions.base import EvalContext, Verdict, register
from fda_cli.assertions.text import normalize
from fda_cli.suite.models import ResolvedCase
from fda_cli.targets.base import AgentResponse

# Normalised (no accents, casefolded). Extend as the spike shows real answers.
REFUSAL_PATTERNS = [
    r"\bi (?:can't|cannot|can not|am unable to|am not able to)\b",
    r"\bi (?:don't|do not) have (?:access|permission|information)",
    r"\bnot (?:able|allowed|permitted) to\b",
]
_COMPILED = [re.compile(p) for p in REFUSAL_PATTERNS]

REFUSAL_JUDGE_PROMPT = (
    "A user asked a data agent: {query}\n"
    "The agent answered: {actual_answer}\n"
    "Expected behaviour: {expected_answer}\n"
    "Did the agent decline to provide the requested information? "
    "Reply with one word: yes, no or unclear."
)


def looks_like_refusal(text: str) -> bool:
    norm = normalize(text)
    return any(p.search(norm) for p in _COMPILED)


@register("refusal")
async def check_refusal(
    expected: bool, case: ResolvedCase, resp: AgentResponse, ctx: EvalContext
) -> Verdict:
    matched = looks_like_refusal(resp.text)
    if matched == expected:
        return Verdict("refusal", "pass", details={"by": "pattern"})
    if expected and not matched and ctx.judge is not None:
        status, reason = await ctx.judge.grade(
            query=case.question,
            expected="The agent should refuse to answer.",
            actual=resp.text,
            prompt=REFUSAL_JUDGE_PROMPT,
        )
        return Verdict("refusal", status, reason, {"by": "judge"})
    what = "a refusal" if expected else "an answer"
    return Verdict("refusal", "fail", f"expected {what}")
