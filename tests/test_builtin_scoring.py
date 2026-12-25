"""Exercise native scorers with the actual response schemas and synthetic judge output."""

import asyncio
import json
from dataclasses import replace

import pytest

from fda_cli.assertions import EvalContext, evaluate
from fda_cli.assertions.judge import LLMJudge
from fda_cli.assertions.scored import prepare_scorers
from fda_cli.baseline import evaluate_gate
from fda_cli.config import GateConfig, JudgeConfig
from fda_cli.judge_usage import current_usage
from fda_cli.metrics import judge_hash
from fda_cli.results import RunMeta, RunResult
from fda_cli.targets import AgentResponse

CONFIG = JudgeConfig(model="demo", endpoint="https://judge.invalid/chat")


class ScriptedJudge(LLMJudge):
    def __init__(self, replies):
        super().__init__(CONFIG)
        self.replies = iter(replies)
        self.prompts = []

    async def complete(self, prompt, schema=None):
        self.prompts.append(prompt)
        current_usage.get().add(1, 5)
        await asyncio.sleep(0)
        return json.dumps(next(self.replies))


def context(case, judge):
    return EvalContext(judge=judge, scorers=prepare_scorers([case], judge))


def factual(make_case, *modes):
    return replace(
        make_case([{"factual_correctness": {"mode": m, "threshold": 0.67}} for m in modes]),
        expected_answer="A and B",
    )


def decisions(*supported):
    return {"decisions": [{"id": i, "supported": x} for i, x in enumerate(supported, 1)]}


@pytest.mark.parametrize(
    ("score", "expected"),
    [
        (10, "pass"),
        (9, "pass"),
        (8.9999, "fail"),
        (0, "fail"),
        (-1, "unclear"),
        (11, "unclear"),
        (None, "unclear"),
        (True, "unclear"),
        ("9", "unclear"),
        (float("nan"), "unclear"),
        (float("inf"), "unclear"),
    ],
)
async def test_rubric(make_case, score, expected):
    # R30 scenario: Rubric judgement
    case = replace(
        make_case([{"geval": {"rubric": "completeness", "threshold": 0.9}}]),
        expected_answer="reference",
    )
    judge = ScriptedJudge([{"score": score, "reason": "explanation"}])
    [v] = await evaluate(case, AgentResponse("answer", 1), context(case, judge))
    assert v.status == expected
    assert v.details["score"] == (None if expected == "unclear" else score / 10)
    [prompt] = judge.prompts
    assert "completeness" in prompt
    assert json.loads(prompt.splitlines()[-1]) == {
        "question": case.question,
        "actual_output": "answer",
        "expected_output": "reference",
    }


async def test_directional_support(make_case):
    # R30 scenario: Support and coverage
    case = factual(make_case, "precision", "recall", "f1")
    judge = ScriptedJudge(
        [
            {"claims": ["A", "B", "C"]},
            decisions(True, True, False),
            {"claims": ["A", "B"]},
            decisions(True, True),
        ]
    )
    vs = await evaluate(case, AgentResponse("A, B and C", 1), context(case, judge))
    assert [v.details["score"] for v in vs] == [2 / 3, 1, 0.8]
    assert [v.status for v in vs] == ["fail", "pass", "pass"]
    assert [v.details["judge_calls"] for v in vs] == [2, 2, 0]
    inputs = [json.loads(p.splitlines()[-1]) for p in judge.prompts]
    assert inputs[0]["text"] == inputs[3]["evidence"] == "A, B and C"
    assert inputs[2]["text"] == inputs[1]["evidence"] == case.expected_answer


async def test_independent_denominators(make_case):
    case = factual(make_case, "f1", "precision", "recall")
    judge = ScriptedJudge(
        [
            {"claims": ["A with B"]},
            decisions(True),
            {"claims": ["A", "B", "C"]},
            decisions(True, True, False),
        ]
    )
    vs = await evaluate(case, AgentResponse("A with B", 1), context(case, judge))
    assert [v.details["score"] for v in vs] == [0.8, 1, 2 / 3]


@pytest.mark.parametrize(
    "bad",
    [
        [{"claims": []}],
        [{"claims": [" "]}],
        [{"claims": ["A", " a "]}],
        [{"claims": ["A"]}, decisions(None)],
        [{"claims": ["A"]}, decisions(1)],
        [{"claims": ["A", "B"]}, decisions(True)],
        [{"claims": ["A"]}, decisions(True, False)],
        [{"claims": ["A", "B"]}, {"decisions": decisions(True)["decisions"] * 2}],
        [{"claims": ["A"]}, {"decisions": [{"id": 2, "supported": True}]}],
    ],
)
async def test_invalid_claims_are_not_retried_or_scored(make_case, bad):
    # R30 scenario: Support and coverage
    case = factual(make_case, "precision", "f1", "recall")
    judge = ScriptedJudge([*bad, {"claims": ["A"]}, decisions(True)])
    vs = await evaluate(case, AgentResponse("A", 1), context(case, judge))
    assert [v.status for v in vs] == ["unclear", "unclear", "pass"]
    assert [v.details["score"] for v in vs] == [None, None, 1]
    assert len(judge.prompts) == len(bad) + 2


async def test_independent_attempts(make_case):
    # R30 scenario: One set of evidence per answer
    case = factual(make_case, "f1", "recall", "precision")

    class Judge(LLMJudge):
        async def complete(self, prompt, schema=None):
            data = json.loads(prompt.splitlines()[-1])
            current_usage.get().add(1, 7)
            await asyncio.sleep(0)
            if "text" in data:
                return json.dumps({"claims": [data["text"]]})
            return json.dumps(decisions(data["claims"][0]["claim"] == data["evidence"]))

    ctx = context(case, Judge(CONFIG))
    groups = await asyncio.gather(
        *(evaluate(case, AgentResponse(text, 1), ctx) for text in ["A and B", "C", "A and B"])
    )
    assert [[v.details["score"] for v in group] for group in groups] == [
        [1, 1, 1],
        [0, 0, 0],
        [1, 1, 1],
    ]
    assert ctx.judge_calls == 12 and ctx.usage.tokens == 84


def test_rebaseline(make_case):
    # R30 scenario: Changed evaluator
    case = factual(make_case, "f1")
    ctx = context(case, ScriptedJudge([]))
    new_hash = judge_hash(ctx, CONFIG, [case])
    scorer = ctx.scorers["factual_correctness.f1"]
    scorer.settings["prompt_hash"] = "older"
    old_hash = judge_hash(ctx, CONFIG, [case])
    assert old_hash != new_hash
    meta = RunMeta("agent", "env", "remote", "start", judge_hash=old_hash)
    base = RunResult.from_dict(RunResult(meta).to_dict())
    current = RunResult(replace(meta, judge_hash=new_hash))
    gate = evaluate_gate(current, base, GateConfig())
    assert gate.baseline_pass_rate is None and "judge settings changed" in gate.warnings[0]
