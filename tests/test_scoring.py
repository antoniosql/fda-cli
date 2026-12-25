import asyncio
from dataclasses import replace

import pytest

from fda_cli.assertions import EvalContext, combine, evaluate
from fda_cli.assertions.scored import prepare_scorers
from fda_cli.cli import main
from fda_cli.config import ConfigError
from fda_cli.judge_usage import JudgeFailure, current_usage
from fda_cli.targets import AgentResponse


class Score:
    def __init__(self, value):
        self.value = value
        self.settings = {"adapter": "test", "version": "1"}
        self.inputs = []

    async def score(self, query, actual, expected):
        self.inputs.append((query, actual, expected))
        current_usage.get().add(2, 20)
        return self.value, "private explanation"


async def test_explanation(make_case):
    # R25 scenario: Correct direction with an omitted explanation
    case = replace(
        make_case(
            [
                {"geval": {"rubric": rubric, "threshold": 0.8}}
                for rubric in ["correctness", "completeness"]
            ]
        ),
        expected_answer="Sales rose due to orders",
    )
    a, b = Score(0.95), Score(0.4)
    ctx = EvalContext(scorers={"geval.correctness": a, "geval.completeness": b})
    vs = await evaluate(case, AgentResponse("Sales rose", 1), ctx)
    assert [v.status for v in vs] == ["pass", "fail"] and combine(vs) == "fail"
    assert a.inputs == b.inputs and ctx.judge_calls == 4 and ctx.usage.tokens == 40


@pytest.mark.parametrize(
    ("values", "expected"),
    [
        ([1, 0.5, 2 / 3], ["pass", "fail", "fail"]),
        ([2 / 3, 1, 0.8], ["fail", "pass", "pass"]),
    ],
)
async def test_factual_modes(make_case, values, expected):
    # R26 scenario: A supported subset of the reference
    # R26 scenario: An unsupported addition
    case = replace(
        make_case(
            [
                {"factual_correctness": {"threshold": 0.75, **mode}}
                for mode in [{"mode": "precision"}, {"mode": "recall"}, {}]
            ]
        ),
        expected_answer="A and B",
    )
    ctx = EvalContext(
        scorers={
            "factual_correctness." + k: Score(v)
            for k, v in zip(["precision", "recall", "f1"], values, strict=True)
        }
    )
    vs = await evaluate(case, AgentResponse("A", 1), ctx)
    assert [v.status for v in vs] == expected
    assert [v.details["score"] for v in vs] == values


@pytest.mark.parametrize(
    ("assertion", "name"),
    [
        ({"geval": {"rubric": "correctness", "threshold": 0.9}}, "geval.correctness"),
        ({"factual_correctness": {"threshold": 0.9}}, "factual_correctness.f1"),
    ],
)
async def test_boundaries(make_case, assertion, name):
    # R25 and R26 scenario: Independent scores and exact boundaries
    # R25 and R26 scenario: Missing or unusable evidence
    case = replace(make_case([assertion, {"numeric": 100}]), expected_answer="100")
    for score, status in [
        (0.90, "pass"),
        (0.89999, "fail"),
        (None, "unclear"),
        (1.1, "unclear"),
        (float("nan"), "unclear"),
        (-1, "unclear"),
    ]:
        ctx = EvalContext(scorers={name: Score(score)})
        vs = await evaluate(case, AgentResponse("90", 1), ctx)
        assert vs[0].status == status and combine(vs) == "fail"
        assert (vs[0].details["score"] is None) == (status == "unclear")
        blank = await evaluate(case, AgentResponse(" ", 1), ctx)
        assert blank[0].reason == "empty_answer" and blank[0].details["judge_calls"] == 0


@pytest.mark.parametrize(
    "bad",
    [
        "geval: {rubric: completeness}",
        "geval: {rubric: bad, threshold: 1}",
        "factual_correctness: {mode: wrong, threshold: 0.1}",
        "factual_correctness: {threshold: .nan}",
        "factual_correctness: {threshold: -1}",
        "geval: {rubric: correctness, threshold: true}",
    ],
)
def test_validate_bad_score(write, capsys, bad):
    # R25 and R26 scenario: Offline validation and selected dependencies
    file = write(
        "score.yaml",
        "version: 1\nagent: sales\ncases:\n- id: a\n  question: q\n"
        f"  expected_answer: a\n  expect:\n  - {bad}\n",
    )
    assert main(["validate", str(file)]) == 2
    assert "score.yaml:8:" in capsys.readouterr().err


def test_preflight(make_case):
    for kind, params in [
        ("geval", {"rubric": "correctness"}),
        ("factual_correctness", {}),
    ]:
        case = make_case([{kind: {"threshold": 1, **params}}])
        with pytest.raises(ConfigError, match=r"judge\.endpoint"):
            prepare_scorers([case], None)
        assert len(prepare_scorers([case], object())) == 1


async def test_failure_and_limits(make_case):
    # R25 and R26 scenario: Judge service failure
    active = 0
    peak = 0

    class Limited(Score):
        async def score(self, *args):
            nonlocal active, peak
            active += 1
            peak = max(peak, active)
            await asyncio.sleep(0.005)
            active -= 1
            if self.value is None:
                raise RuntimeError("PRIVATE")
            return self.value, "ok"

    case = make_case([{"geval": {"rubric": "correctness", "threshold": 1}}])
    adapter = Limited(1)
    ctx = EvalContext(scorers={"geval.correctness": adapter}, limit=asyncio.Semaphore(2))
    await asyncio.gather(*(evaluate(case, AgentResponse("a", 1), ctx) for _ in range(5)))
    assert peak == 2
    adapter.value = None
    with pytest.raises(JudgeFailure, match="geval evaluator failed"):
        await evaluate(case, AgentResponse("a", 1), ctx)
