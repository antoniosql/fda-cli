"""Conversation budgets, isolated attempts, final grading and interrupted turns."""

import asyncio
import csv
import json
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from fda_cli.assertions import EvalContext
from fda_cli.assertions.judge import LLMJudge
from fda_cli.baseline import evaluate_gate
from fda_cli.cli import main
from fda_cli.config import GateConfig, JudgeConfig
from fda_cli.results import RunMeta, RunResult
from fda_cli.runner import FatalTargetError, Runner
from fda_cli.suite.loader import load_suites
from fda_cli.targets import AgentResponse, FakeTarget, TargetError
from fda_cli.targets.base import Exchange


@pytest.mark.parametrize(
    ("budget", "statuses", "questions"),
    [
        (2, ["not_run", "not_run"], 0),
        (3, ["incomplete", "not_run"], 3),
        (5, ["incomplete", "not_run"], 3),
        (6, ["pass", "not_run"], 6),
        (7, ["pass", "pass"], 7),
    ],
)
async def test_whole_repetitions_in_suite_order(make_case, budget, statuses, questions):
    # R7 scenario: Whole conversation budget
    # R34 scenario: Partial case
    first = replace(
        make_case([{"numeric": 3}], id="one", question="online?", repeat=2, policy="any"),
        turns=("2025?", "Spain?"),
    )
    second = make_case([{"numeric": 1}], id="two", question="plain")
    target = FakeTarget({"2025?": ["10", "11"], "Spain?": "5", "online?": "3", "plain": "1"})
    runner = Runner(target, EvalContext(), max_questions=budget, concurrency=1)
    cases = await runner.run([first, second])
    assert [case.status for case in cases] == statuses
    assert runner.questions_asked == len(target.calls) == questions
    result = RunResult(RunMeta("sales", "test", "remote", "start"), cases)
    assert result.metrics["conversations"]["questions_asked"] == questions
    assert result.metrics["conversations"]["questions_planned"] == 7
    assert evaluate_gate(result, None, GateConfig()).passed == (budget == 7)
    for i, attempt in enumerate(cases[0].attempts):
        assert target.histories[3 * i] == ()
        initial = str(10 + i)
        assert target.histories[3 * i + 2] == (Exchange("2025?", initial), Exchange("Spain?", "5"))
        assert [t.answer for t in attempt.turns] == [initial, "5"]
        assert attempt.answer == "3" and len(attempt.verdicts) == 1
    if budget == 7:
        assert target.histories[-1] == ()


async def test_final_only_checks_and_judge_context(make_case):
    # R7 scenario: Final response and failure
    case = replace(
        make_case(
            [
                {"numeric": 3},
                {"max_latency_s": 1},
                {"llm_judge": {"expected_answer": "three"}},
                {"geval": {"rubric": "completeness", "threshold": 0.9}},
                {"factual_correctness": {"mode": "precision", "threshold": 0.8}},
            ],
            question="¿Y online?",
        ),
        turns=("¿Pedidos en 2025?", "¿Y en España?"),
        expected_answer="three",
    )

    class TimedTarget(FakeTarget):
        async def _ask_turn(self, question, previous):
            if question == case.question:
                return AgentResponse("3", 0.4)
            return AgentResponse("PRIVATE 10", 12, raw_text="PRIVATE export")

    judge = SimpleNamespace(grade=AsyncMock(return_value=("pass", "")))
    scorers = {
        name: SimpleNamespace(settings={}, score=AsyncMock(return_value=(1, "OK")))
        for name in ("geval.completeness", "factual_correctness.precision")
    }
    runner = Runner(TimedTarget({}), EvalContext(judge=judge, scorers=scorers))
    [result] = await runner.run([case])
    assert result.status == "pass" and runner.questions_asked == 3
    assert result.metrics["latency"]["p95_s"] == 0.4
    assert [t.latency_s for t in result.attempts[0].turns] == [12, 12]
    judge.grade.assert_awaited_once()
    request = judge.grade.await_args.kwargs
    assert request["actual"] == "3" and "PRIVATE" not in repr(request)
    assert json.loads(request["query"]) == {
        "prior_questions": list(case.turns),
        "question": case.question,
    }
    for scorer in scorers.values():
        scorer.score.assert_awaited_once_with(request["query"], "3", "three")


async def test_refusal_fallback_receives_only_final_reply(make_case):
    # R7 scenario: Final response and failure
    case = replace(make_case([{"refusal": True}], question="That one?"), turns=("Restricted?",))
    judge = SimpleNamespace(grade=AsyncMock(return_value=("unclear", "")))
    target = FakeTarget({"Restricted?": "PRIVATE", "That one?": "Maybe"})
    [result] = await Runner(target, EvalContext(judge=judge)).run([case])
    assert result.status == "unclear"
    judge.grade.assert_awaited_once()
    request = judge.grade.await_args.kwargs
    assert "PRIVATE" not in repr(request) and request["actual"] == "Maybe"
    assert json.loads(request["query"])["prior_questions"] == ["Restricted?"]


async def test_literal_prompt_fields_in_prior_questions(make_case):
    # R7 scenario: Final response and failure
    case = replace(
        make_case([{"llm_judge": {"expected_answer": "three"}}], question="And online?"),
        turns=("What are {expected_answer} and {actual_answer}?",),
    )
    config = JudgeConfig(model="demo", endpoint="https://judge.invalid/v1/responses")
    judge = LLMJudge(config, prompt="{query}\n{expected_answer}\n{actual_answer}")
    judge.complete = AsyncMock(return_value="yes")
    try:
        target = FakeTarget({case.turns[0]: "PRIVATE", case.question: "3"})
        [result] = await Runner(target, EvalContext(judge=judge)).run([case])
        assert result.status == "pass"
        query, expected, actual = judge.complete.await_args.args[0].splitlines()
        assert json.loads(query)["prior_questions"] == list(case.turns)
        assert (expected, actual) == ("three", "3")
    finally:
        await judge.aclose()


async def test_unusable_prior_reply_counts_recovered_task(make_case):
    # R7 scenario: Final response and failure
    class EmptyTask(FakeTarget):
        async def _ask_turn(self, question, previous):
            return AgentResponse(" ", 2, task_recoveries=1)

    case = replace(make_case([{"numeric": 3}]), turns=("first",))
    runner = Runner(EmptyTask({}), EvalContext())
    [result] = await runner.run([case])
    assert result.status == "error" and runner.questions_asked == 1
    assert result.metrics["tasks"] == {"completed": 1, "recovered": 1, "recoveries": 1}
    assert result.metrics["latency"]["count"] == 0


@pytest.mark.parametrize(
    ("failure", "answer"),
    [(1, TargetError("no response")), (2, "  \n"), (2, TargetError("oops")), (3, TargetError("x"))],
)
async def test_stop_at_failed_turn(make_case, failure, answer):
    # R7 scenario: Final response and failure
    case = replace(
        make_case([{"llm_judge": {"expected_answer": "three"}}], question="three"),
        turns=("one", "two"),
    )
    target = FakeTarget(
        {**dict.fromkeys(case.questions, "good"), case.questions[failure - 1]: answer}
    )
    judge = SimpleNamespace(grade=AsyncMock())
    runner = Runner(target, EvalContext(judge=judge))
    [result] = await runner.run([case])
    [attempt] = result.attempts
    assert result.status == "error" and attempt.failed_turn == failure
    assert result.metrics["conversations"]["questions_asked"] == runner.questions_asked == failure
    assert target.calls == list(case.questions[:failure])
    assert [t.answer for t in attempt.turns] == ["good"] * (failure - 1)
    assert attempt.answer is attempt.latency_s is None and not attempt.verdicts
    judge.grade.assert_not_awaited()


async def test_fatal_error_preserves_prior_evidence_and_drains(make_case):
    # R7 scenario: Final response and failure
    # R34 scenario: Clean termination
    case = replace(make_case([{"numeric": 3}], question="last"), turns=("one", "two"))
    target = FakeTarget({"one": "first answer", "two": TargetError("denied", fatal=True)})
    target.aclose = AsyncMock()
    recorded = []
    runner = Runner(target, EvalContext(), on_case_done=recorded.append, concurrency=1)
    with pytest.raises(FatalTargetError, match="denied"):
        await runner.run([case, replace(case, id="queued")])
    assert target.calls == ["one", "two"] and runner.questions_asked == 2
    partial, queued = recorded
    assert queued.status == "not_run" and queued.attempts == []
    assert partial.attempts[0].failed_turn == 2
    assert partial.attempts[0].turns[0].answer == "first answer"
    target.aclose.assert_awaited_once()


async def test_one_slot_per_conversation(make_case):
    # R7 scenario: Whole conversation budget
    # R7 scenario: Isolated exchanges
    case = replace(make_case([{"numeric": 3}], question="last"), turns=("first",))

    class YieldingTarget(FakeTarget):
        async def _ask_turn(self, question, previous):
            await asyncio.sleep(0)
            return await super()._ask_turn(question, previous)

    target = YieldingTarget({"first": "A", "other": "B", "last": "3"})
    await Runner(target, EvalContext(), concurrency=1).run(
        [case, replace(case, id="second", turns=("other",))]
    )
    assert target.calls == ["first", "last", "other", "last"]
    assert target.histories[-1] == (Exchange("other", "B"),)


def test_example_against_fictional_orders(monkeypatch, tmp_path):
    # R7 scenario: Isolated exchanges
    # R7 scenario: Comparable conversations
    root = Path(__file__).resolve().parents[1]
    example = root / "examples/conversations"
    follow, direct = load_suites([example / "suite.yaml"]).cases
    with (root / "tests/live/fda_orders.csv").open(encoding="utf-8-sig") as file:
        year = [row for row in csv.DictReader(file) if row["order_date"].startswith("2025-")]
    spain = [row for row in year if row["market"] == "Spain"]
    online = [row for row in spain if row["channel"] == "Online"]
    counts = [str(len(rows)) for rows in (year, spain, online)]
    target = FakeTarget(
        {**dict(zip(follow.questions, counts, strict=True)), direct.question: counts[-1]}
    )
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("FDA_CLI_WORKSPACE_ID", "workspace")
    monkeypatch.setenv("FDA_CLI_SALES_AGENT_ID", "demo")
    monkeypatch.setattr("fda_cli.auth.make_credential", lambda *_: object())
    monkeypatch.setattr("fda_cli.targets.mcp_remote.McpRemoteTarget", lambda *a, **k: target)
    cfg = str(example / "fda-cli.yaml")
    assert main(["validate", "--config", cfg]) == 0
    assert main(["run", "--config", cfg, "--agent", "sales", "--env", "lab", "--out", "run"]) == 0
    result = RunResult.read(Path("run/results.json"))
    assert result.usage.questions_asked == len(target.calls) == 7
    assert result.metrics["conversations"]["started"] == 2
    assert result.metrics["latency"]["count"] == 3
    assert result.count("pass") == 2 and result.gate.passed
