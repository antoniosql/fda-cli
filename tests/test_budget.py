"""Question budgets, partial evidence and target lifetimes (R34)."""

import asyncio
import json
import xml.etree.ElementTree as ET
from unittest.mock import AsyncMock

import pytest

from fda_cli.assertions import EvalContext
from fda_cli.baseline import classify, evaluate_gate
from fda_cli.cli import main
from fda_cli.config import GateConfig
from fda_cli.results import RunMeta, RunResult
from fda_cli.runner import FatalTargetError, Runner
from fda_cli.targets import AgentResponse, FakeTarget, TargetError


@pytest.mark.parametrize("policy", ["majority", "all", "any"])
async def test_reserve_repeats_in_suite_order(make_case, policy):
    # R34 scenario: Partial case
    ready = asyncio.Event()

    class SlowFirst(FakeTarget):
        async def ask(self, question, history=()):
            if question == "first":
                await ready.wait()
            else:
                ready.set()
            return await super().ask(question, history)

    cases = [
        make_case([{"numeric": 1}], id=name, question=name, repeat=3, policy=policy)
        for name in ("first", "second", "third")
    ]
    target = SlowFirst({"first": "1", "second": "1", "third": "1"})
    target.aclose = AsyncMock()
    runner = Runner(target, EvalContext(), concurrency=2, max_questions=5)
    results = await asyncio.wait_for(runner.run(cases), timeout=2)
    assert [r.status for r in results] == ["pass", "incomplete", "not_run"]
    assert [len(r.attempts) for r in results] == [3, 2, 0]
    assert target.calls == ["second", "second", "first", "first", "first"]
    assert runner.questions_asked == 5
    target.aclose.assert_awaited_once()
    meta = RunMeta("sales", "test", "remote", "start")
    current = RunResult(meta, results)
    previous = FakeTarget(dict.fromkeys(("first", "second", "third"), "0"))
    baseline = RunResult(meta, await Runner(previous, EvalContext()).run(cases))
    classify(current, baseline)
    assert results[1].baseline_status == "incomplete"
    assert results[1].deltas_pp == {}
    assert current.metrics["unstarted"] == 4
    assert current.count("pass") == 1
    gate = evaluate_gate(current, baseline, GateConfig())
    assert not gate.passed and not gate.regressions


def test_only_partial_case_fails_cli(write, tmp_path, monkeypatch, capsys):
    # R34 scenario: Partial case
    config = write(
        "fda-cli.yaml",
        """version: 1
agents:
  sales:
    suites: suites
    environments:
      lab: {workspace_id: workspace, data_agent_id: demo}
run: {max_questions: 2}
gate: {fail_on_critical: false, max_new_failures: null, max_drop_pp: null}
""",
    )
    write(
        "suites/orders.yaml",
        """version: 1
agent: sales
cases:
  - id: orders
    question: Count orders.
    policy: any
    repeat: 3
    expect: [{numeric: 19}]
""",
    )
    target = FakeTarget({"Count orders.": "PRIVATE 19"})
    monkeypatch.setattr("fda_cli.auth.make_credential", lambda method: None)
    monkeypatch.setattr("fda_cli.targets.mcp_remote.McpRemoteTarget", lambda *a, **kw: target)
    out = tmp_path / "out"
    args = ["run", "--config", str(config), "--agent", "sales", "--env", "lab", "--out", str(out)]
    assert main(args) == 1
    console = capsys.readouterr().out
    result = RunResult.read(out / "results.json")
    assert result.pass_rate is None and result.gate and not result.gate.passed
    assert result.count("incomplete") == 1 and not result.count("not_run")
    assert result.usage.questions_asked == len(target.calls) == 2
    assert result.metrics["attempt_pass_rate"] == 1
    case = json.loads((out / "results.jsonl").read_text("utf8"))
    assert case["status"] == "incomplete" and case["metrics"]["unstarted"] == 1
    assert [a["status"] for a in case["attempts"]] == ["pass", "pass"]
    report = (out / "report.md").read_text("utf8")
    xml = (out / "junit.xml").read_text("utf8")
    for text in (console, report, xml):
        assert "incomplete" in text and "2/3" in text and "PRIVATE" not in text
    assert ET.fromstring(xml).attrib["skipped"] == "1"
    assert main(["report", str(out / "results.json")]) == 0
    assert capsys.readouterr().out == report


@pytest.mark.parametrize("fatal", [True, False])
async def test_stop_calls_and_drain_workers_before_close(make_case, fatal):
    # R34 scenario: Clean termination
    started = asyncio.Event()
    events = []

    class FailingTarget:
        async def ask(self, question, history):
            events.append(question)
            if question == "failing":
                await started.wait()
                if fatal:
                    raise TargetError("agent not published", fatal=True)
                raise RuntimeError("unexpected failure")
            started.set()
            try:
                await asyncio.Event().wait()
            finally:
                await asyncio.sleep(0)
                events.append("drained")

        async def aclose(self):
            events.append("closed")

    cases = [
        make_case([{"numeric": 1}], id=name, question=name)
        for name in ("failing", "in-flight", "queued")
    ]
    runner = Runner(FailingTarget(), EvalContext(), concurrency=2)
    with pytest.raises(FatalTargetError if fatal else RuntimeError):
        await asyncio.wait_for(runner.run(cases), timeout=2)
    assert events == ["failing", "in-flight", "drained", "closed"]
    assert runner.questions_asked == 2


async def test_cancel_retains_completed_attempts(make_case):
    # R34 scenario: Clean termination
    started = asyncio.Event()
    recorded = []

    class PausedTarget:
        calls = 0
        closed = False

        async def ask(self, question, history):
            self.calls += 1
            if self.calls == 2:
                started.set()
                await asyncio.Event().wait()
            return AgentResponse("19", 0.1)

        async def aclose(self):
            self.closed = True

    target = PausedTarget()
    runner = Runner(target, EvalContext(), on_case_done=recorded.append)
    task = asyncio.create_task(runner.run([make_case([{"numeric": 19}], repeat=3)]))
    await asyncio.wait_for(started.wait(), timeout=2)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert target.closed and runner.questions_asked == 2
    [partial] = recorded
    assert partial.status == "incomplete" and len(partial.attempts) == 1
