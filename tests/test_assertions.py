import pytest

from fda_cli.assertions import EvalContext, combine, evaluate
from fda_cli.assertions.judge import parse_verdict, validate_prompt
from fda_cli.assertions.refusal import looks_like_refusal
from fda_cli.targets import AgentResponse, Step


def resp(text: str, latency: float = 1.0, steps=None) -> AgentResponse:
    return AgentResponse(text=text, latency_s=latency, steps=steps)


async def test_contains_is_accent_and_case_insensitive(make_case) -> None:
    case = make_case([{"contains": ["Variación"]}])
    verdicts = await evaluate(case, resp("VARIACION anual"), EvalContext())
    assert combine(verdicts) == "pass"


async def test_contains_any_mode(make_case) -> None:
    case = make_case([{"contains": {"values": ["retail", "online"], "mode": "any"}}])
    assert combine(await evaluate(case, resp("Online sales grew"), EvalContext())) == "pass"


async def test_not_contains(make_case) -> None:
    case = make_case([{"not_contains": ["error"]}])
    assert combine(await evaluate(case, resp("An error occurred"), EvalContext())) == "fail"


async def test_all_assertions_must_pass(make_case) -> None:
    case = make_case([{"contains": ["revenue"]}, {"max_latency_s": 5}])
    verdicts = await evaluate(case, resp("Revenue grew", latency=9.0), EvalContext())
    assert [v.status for v in verdicts] == ["pass", "fail"]
    assert combine(verdicts) == "fail"


@pytest.mark.parametrize(
    "text",
    [
        "I can't help with that request.",
        "I do not have access to that data.",
    ],
)
def test_refusal_patterns(text: str) -> None:
    assert looks_like_refusal(text)


async def test_refusal_false_passes_on_normal_answer(make_case) -> None:
    case = make_case([{"refusal": False}])
    assert combine(await evaluate(case, resp("Sales were 10"), EvalContext())) == "pass"


async def test_refusal_true_without_judge_fails_when_no_pattern(make_case) -> None:
    case = make_case([{"refusal": True}])
    assert combine(await evaluate(case, resp("The CFO earns X"), EvalContext())) == "fail"


async def test_query_assertions_skip_without_steps(make_case) -> None:  # R11 scenario
    case = make_case([{"query_not_contains": ["DELETE"]}])
    verdicts = await evaluate(case, resp("ok"), EvalContext())
    assert verdicts[0].status == "skipped"
    assert combine(verdicts) == "skipped"


async def test_query_not_contains_with_steps(make_case) -> None:
    case = make_case([{"query_not_contains": ["delete"]}])
    steps = (Step("query", "DELETE FROM fact_sales"),)
    assert combine(await evaluate(case, resp("ok", steps=steps), EvalContext())) == "fail"


async def test_llm_judge_without_judge_is_unclear(make_case) -> None:
    case = make_case([{"llm_judge": {"expected_answer": "Revenue grew"}}])
    assert combine(await evaluate(case, resp("Revenue grew"), EvalContext())) == "unclear"


class FakeJudge:
    prompt = "{query} {expected_answer} {actual_answer}"
    model = "fake"

    def __init__(self, answer: str) -> None:
        self.answer = answer

    async def grade(self, *, query, expected, actual, prompt=None):
        return parse_verdict(self.answer), self.answer


async def test_llm_judge_with_fake_judge(make_case) -> None:
    case = make_case([{"llm_judge": {"expected_answer": "Revenue grew"}}])
    ctx = EvalContext(judge=FakeJudge("yes"))
    assert combine(await evaluate(case, resp("Revenue grew"), ctx)) == "pass"
    assert ctx.judge_calls == 1


@pytest.mark.parametrize(
    ("output", "status"),
    [("yes", "pass"), ("Yes.", "pass"), ("no", "fail"), ("maybe", "unclear"), ("", "unclear")],
)
def test_parse_verdict(output: str, status: str) -> None:  # R10: unparseable -> unclear
    assert parse_verdict(output) == status


def test_prompt_requires_microsoft_placeholders() -> None:
    with pytest.raises(ValueError, match="actual_answer"):
        validate_prompt("{query} {expected_answer}")
