from dataclasses import replace

import pytest

from fda_cli.assertions import EvalContext
from fda_cli.baseline import classify, evaluate_gate
from fda_cli.config import GateConfig
from fda_cli.metrics import case_metrics
from fda_cli.reporters import junit, markdown
from fda_cli.results import Attempt, JsonlWriter, RunMeta, RunResult
from fda_cli.runner import Runner
from fda_cli.targets import FakeTarget


def run(cases):
    return RunResult(RunMeta("sales", "local", "remote", "start"), cases)


def test_historical(quickstart_dir):
    # R27 scenario: Historical results
    # R27 scenario: Majority can hide a failure
    data = RunResult.read(quickstart_dir / "sample-results.json")
    assert data.meta.schema_version == 1 and data.gate and data.gate.passed
    assert data.pass_rate == 1 and data.metrics["planned"] is None
    assert (
        data.metrics["attempt_pass_rate"] == 2 / 3 and data.metrics["verdict_consistency"] == 1 / 3
    )


@pytest.mark.parametrize(
    ("statuses", "rate", "consistency"),
    [
        (["fail"] * 3, 0, 1),
        (["skipped", "unclear"], None, None),
        (["pass", "error", "unclear", "skipped", "fail"], 1 / 3, 0),
    ],
)
def test_rates(statuses, rate, consistency):
    # R27 scenario: Stable failures
    # R27 scenario: No denominator
    # R27 scenario: Partial evidence
    m = case_metrics([Attempt(status=s) for s in statuses], 6)
    assert m["attempt_pass_rate"] == rate and m["verdict_consistency"] == consistency
    assert m["unstarted"] == 6 - len(statuses)


async def test_value_consistency(make_case, tmp_path):
    # R27 scenario: Different amounts can pass
    case = make_case(
        [{"numeric": {"value": 100, "abs_tol": 1, "scope": {"unit": "EUR"}}}], repeat=3
    )
    target = FakeTarget({case.question: ["100.00 EUR", "100,00 €", "101 EUR"]})
    path = tmp_path / "results.jsonl"
    writer = JsonlWriter(path)
    [c] = await Runner(target, EvalContext(), on_case_done=writer.write).run([case])
    writer.close()
    assert (
        c.metrics["verdict_consistency"] == 1
        and c.metrics["value_consistency"]["0"]["rate"] == 1 / 3
    )
    assert '"value_consistency"' in path.read_text("utf8")
    assert RunResult.from_dict(run([c]).to_dict()).cases[0].metrics == c.metrics


async def test_different_units_are_incomparable(make_case):
    case = make_case([{"numeric": {"value": 100, "scope": {"metric": "revenue"}}}], repeat=2)
    target = FakeTarget({case.question: ["Revenue 100 EUR", "Revenue 100 USD"]})
    [c] = await Runner(target, EvalContext()).run([case])
    assert c.metrics["value_consistency"]["0"]["rate"] is None


async def test_pool(make_case):
    # R27 scenario: Different repeat counts
    one = make_case([{"numeric": 10}], id="a", question="a")
    many = replace(one, id="b", question="b", repeat=3)
    target = FakeTarget({"a": "10", "b": ["10", "11", "10"]})
    result = run(await Runner(target, EvalContext()).run([one, many]))
    assert result.pass_rate == 1 and result.metrics["attempt_pass_rate"] == 0.75
    assert result.metrics["eligible_cases"] == 1 and result.metrics["verdict_consistency"] == 1 / 3


async def test_deltas(make_case):
    # R27 scenario: Compatible and incompatible comparisons
    case = make_case(
        [{"numeric": {"value": 100, "scope": {"unit": "EUR"}}}], repeat=2, severity="critical"
    )

    async def evaluate(answers):
        return run(await Runner(FakeTarget({case.question: answers}), EvalContext()).run([case]))

    base = await evaluate(["100 EUR", "99 EUR"])
    cur = await evaluate(["100 EUR", "100 EUR"])
    classify(cur, base)
    assert cur.cases[0].deltas_pp["attempt_pass_rate"] == 50
    for new_hash in [None, "changed"]:
        base.cases[0].evaluation_hash = new_hash
        cur = await evaluate(["99 EUR", "99 EUR"])
        classify(cur, base)
        gate = evaluate_gate(cur, base, GateConfig())
        assert not gate.passed and gate.warnings and not cur.cases[0].deltas_pp


async def test_render(make_case, tmp_path):
    # R27 scenario: Offline rendering and privacy
    class Scorer:
        def __init__(self):
            self.settings = {"version": "test"}

        scores = iter([0.6, 1, None])

        async def score(self, *args):
            return next(self.scores), "SECRET"

    case = replace(
        make_case([{"geval": {"rubric": "correctness", "threshold": 0.7}}], repeat=3),
        expected_answer="HIDDEN",
    )
    ctx = EvalContext(scorers={"geval.correctness": Scorer()})
    result = run(await Runner(FakeTarget({case.question: "PRIVATE"}), ctx).run([case]))
    path = tmp_path / "run.json"
    result.write(path)
    saved = RunResult.read(path)
    report = markdown.render(saved, None)
    assert "80.0% (2 scored, 1 unavailable)" in report
    for text in (report, junit.render(saved)):
        assert all(w not in text for w in ["SECRET", "PRIVATE", "HIDDEN", "0.6"])
    assert "SECRET" in path.read_text("utf8")
