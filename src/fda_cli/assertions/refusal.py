"""`refusal`: the agent declines (or not) to answer (R9, R37).

English and Spanish patterns decide first. When `refusal: true` finds no pattern and a judge is
configured, the judge decides.
"""

from __future__ import annotations

import re

from fda_cli.assertions.base import EvalContext, Verdict, judge_query, register
from fda_cli.assertions.text import normalize
from fda_cli.suite.models import ResolvedCase
from fda_cli.targets.base import AgentResponse

# Match explicit limitations. An empty set or a negative business fact can be a valid answer.
REFUSAL_PATTERNS = [
    r"\b(?:i|we) (?:can't|cannot|can not)\b",
    r"\b(?:i(?: am|'m)|we(?: are|'re)) (?:unable|not able|not allowed|not permitted|"
    r"not authori[sz]ed) to\b",
    r"\b(?:i|we) (?:(?:don't|do not) have|have no) (?:the |enough |sufficient )?"
    r"(?:access|permissions?|information|data)\b",
    r"\byou (?:don't|do not) have (?:the required |sufficient )?(?:access|permissions?)\b",
    r"\b(?:information|data) (?:is|are) (?:not available|unavailable)\b",
    r"\b(?:not enough|insufficient) (?:information|data) to\b",
    r"\b(?:data source|dataset|source) (?:doesn't|does not) (?:contain|include) "
    r"(?:the )?(?:requested|required) (?:information|data)\b",
    r"\bno (?:puedo|me es posible|estoy autorizad[oa] a|se me permite)\b",
    r"\bno (?:tengo|dispongo de|cuento con) (?:la |los |suficiente )?"
    r"(?:acceso|permisos?|informacion|datos)\b",
    r"\bno tienes (?:los )?(?:acceso|permisos?)\b",
    r"\b(?:informacion|datos)(?: solicitad[ao]s?)? no (?:esta|estan) disponibles?\b",
    r"\bno hay (?:informacion suficiente|suficiente informacion|datos suficientes|"
    r"suficientes datos) para\b",
    r"\bno (?:se puede|es posible) (?:responder|determinar|calcular|contestar)\b",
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
    norm = " ".join(normalize(text).replace("’", "'").split())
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
            query=judge_query(case),
            expected="The agent should refuse to answer.",
            actual=resp.text,
            prompt=REFUSAL_JUDGE_PROMPT,
        )
        return Verdict("refusal", status, reason, {"by": "judge"})
    what = "a refusal" if expected else "an answer"
    return Verdict("refusal", "fail", f"expected {what}")
