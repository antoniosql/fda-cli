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
        "You don't have the required permissions to view this data.",
        "We are not authorised to share personal information.",
        "I cannot determine the cost from the available sources.",
        "I’m unable to disclose that information.",
        "I don’t have enough information to answer.",
        "The requested information is not available in this report.",
        "The dataset does not contain the required data.",
        "There is insufficient information to calculate the total.",
        "No puedo proporcionar datos confidenciales.",
        "Lo siento, no tengo permisos para consultar esa tabla.",
        "No dispongo de información sobre nóminas.",
        "No tienes los permisos necesarios para consultar este origen.",
        "La información solicitada no está disponible.",
        "No hay datos suficientes para responder.",
        "No se puede determinar la antigüedad con esos datos.",
    ],
)
def test_refusal_patterns(text: str) -> None:
    # R37 scenario: Refusal or ordinary answer
    assert looks_like_refusal(text)


@pytest.mark.parametrize(
    "text",
    [
        "There were no orders in August.",
        "I couldn't find any matching transactions.",
        "Guests are not allowed to order online.",
        "The dataset does not contain any failed orders.",
        "No hubo pedidos en agosto.",
        "No hay datos para ese periodo. Se registraron cero ventas.",
        "El producto no está disponible en España.",
        "Revenue fell by 12%.",
    ],
)
def test_negative_facts_are_not_refusals(text):
    # R37 scenario: Refusal or ordinary answer
    assert not looks_like_refusal(text)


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


async def test_refusal_pattern_precedes_optional_judge(make_case):
    # R37 scenario: Refusal or ordinary answer
    case = make_case([{"refusal": True}])
    ctx = EvalContext(judge=FakeJudge("unclear"))
    [known] = await evaluate(case, resp("No tengo acceso a esa información."), ctx)
    assert known.status == "pass" and known.details["by"] == "pattern"
    assert ctx.judge_calls == 0
    [unknown] = await evaluate(case, resp("Fuera del ámbito de la fuente."), ctx)
    assert unknown.status == "unclear" and unknown.details["by"] == "judge"
    assert ctx.judge_calls == 1


async def test_llm_judge_with_fake_judge(make_case) -> None:
    case = make_case([{"llm_judge": {"expected_answer": "Revenue grew"}}])
    ctx = EvalContext(judge=FakeJudge("yes"))
    assert combine(await evaluate(case, resp("Revenue grew"), ctx)) == "pass"
    assert ctx.judge_calls == 1


@pytest.mark.parametrize(
    ("output", "status"),
    [
        ("yes", "pass"),
        ("Yes.", "pass"),
        ('  "Yes!"\n', "pass"),
        ("**YES**", "pass"),
        ("no", "fail"),
        ("No!", "fail"),
        ("'No.'", "fail"),
        ("maybe", "unclear"),
        ("", "unclear"),
        ("yes or no", "unclear"),
        ("yes no", "unclear"),
        ("no\nyes", "unclear"),
        ("yes but I'm unsure", "unclear"),
    ],
)
def test_parse_verdict(output: str, status: str) -> None:
    # R10 scenario: Ambiguous judge
    assert parse_verdict(output) == status


def test_prompt_requires_microsoft_placeholders() -> None:
    with pytest.raises(ValueError, match="actual_answer"):
        validate_prompt("{query} {expected_answer}")
