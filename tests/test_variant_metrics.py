"""Pair denominators measure questions, not combinations of attempted answers."""

from dataclasses import replace

import pytest

from fda_cli.assertions import EvalContext
from fda_cli.metrics import run_metrics
from fda_cli.results import Attempt, CaseResult
from fda_cli.runner import Runner
from fda_cli.suite.models import ConsistencySpec
from fda_cli.targets import FakeTarget


def variant(name, language, *statuses, group="returns", agent="sales", status=None):
    return CaseResult(
        name,
        agent,
        "suite.yaml",
        f"Question {name}",
        "major",
        [],
        "majority",
        status or statuses[0],
        attempts=[Attempt(status=s) for s in statuses],
        repeat=len(statuses),
        consistency={"group": group, "language": language},
    )


def test_one_pair_per_variant():
    # R44 scenario: Same-language and cross-language agreement
    en = variant("a", "en", "pass")
    uk = variant("b", "EN-GB", "pass", "pass", "pass")
    es = variant("c", "es-MX", "fail", "fail")
    metrics = run_metrics([uk, es, en])
    assert metrics["started"] == 6 and metrics["attempt_pass_rate"] == 4 / 6
    assert metrics["eligible_cases"] == 2 and metrics["verdict_consistency"] == 1
    results = metrics["consistency"]
    assert results == run_metrics([en, uk, es])["consistency"]
    assert results["paraphrases"]["verdict"] == {"matching": 1, "pairs": 1, "rate": 1}
    assert results["translations"]["verdict"] == {"matching": 0, "pairs": 2, "rate": 0}
    [group] = results["groups"]
    assert group["members"] == {"a": "en", "b": "EN-GB", "c": "es-MX"}
    assert group["paraphrases"] == results["paraphrases"]
    assert group["translations"] == results["translations"]
    assert [p["value"] for p in group["comparisons"]] == ["not_applicable"] * 3
    assert [(p["left"], p["right"], p["verdict"]) for p in group["comparisons"]] == [
        ("a", "b", "match"),
        ("a", "c", "different"),
        ("b", "c", "different"),
    ]


def test_no_cross_group_or_cross_agent_pair():
    # R44 scenario: Same-language and cross-language agreement
    cases = [
        variant("a", "en", "fail"),
        variant("b", "fr", "fail"),
        variant("c", "es", "pass", group="orders"),
        variant("d", "fr", "fail", group="orders"),
        variant("a", "de", "pass", agent="other"),
        replace(variant("e", "es", "pass"), consistency=None),
    ]
    results = run_metrics(cases)
    assert results["attempt_pass_rate"] == 3 / 6
    stats = results["consistency"]
    assert len(stats["groups"]) == 3
    assert stats["translations"]["verdict"] == {"matching": 1, "pairs": 2, "rate": 0.5}
    assert stats["paraphrases"]["total"] == 0
    assert "consistency" not in run_metrics([cases[-1]])


@pytest.mark.parametrize(
    ("statuses", "final", "reason"),
    [
        (["fail", "pass", "pass"], "pass", "unstable_verdict"),
        (["pass", "unclear", "pass"], "pass", "non_decisive"),
        (["error", "pass", "pass"], "pass", "non_decisive"),
        (["skipped", "pass", "pass"], "pass", "non_decisive"),
        (["error"], "error", "non_decisive"),
        (["unclear"], "unclear", "non_decisive"),
        (["pass"], "incomplete", "non_decisive"),
        ([], "not_run", "non_decisive"),
        ([], "skipped", "non_decisive"),
        ([], "pass", "incomplete"),
    ],
)
def test_unavailable_variants(statuses, final, reason):
    # R44 scenario: Missing coverage and repetitions
    a = variant("a", "es", *statuses, status=final)
    b = variant("b", "fr", "pass")
    metrics = run_metrics([a, b])["consistency"]
    [pair] = metrics["groups"][0]["comparisons"]
    assert pair["verdict"] == pair["value"] == "unavailable"
    assert pair["reason"] == reason
    assert metrics["translations"]["total"] == 1
    assert metrics["translations"]["value"] == {"matching": 0, "pairs": 0, "rate": None}
    assert metrics["translations"]["verdict"]["rate"] is None


async def test_value_agreement_and_repeat_instability(make_case):
    # R44 scenario: Distinct answers within tolerance
    # R44 scenario: Missing coverage and repetitions
    def case(name, lang, repeat):
        numeric = {"value": 100, "abs_tol": 1, "scope": {"unit": "EUR"}}
        base = make_case([{"numeric": numeric}], id=name, question=name, repeat=repeat)
        return replace(base, consistency=ConsistencySpec(group="revenue", language=lang))

    cases = [case("a", "en", 3), case("b", "en-US", 1), case("c", "es", 2)]
    answers = {"a": "EUR 100", "b": "100.00 EUR", "c": "101,00 €"}
    target = FakeTarget(answers)
    results = await Runner(target, EvalContext()).run(cases)
    assert len(target.calls) == 6 and all(c.status == "pass" for c in results)
    stats = run_metrics(results)["consistency"]
    assert stats["paraphrases"]["value"]["rate"] == 1
    assert stats["translations"]["value"] == {"matching": 0, "pairs": 2, "rate": 0}
    assert stats["paraphrases"]["verdict"]["rate"] == stats["translations"]["verdict"]["rate"] == 1

    target = FakeTarget({**answers, "c": ["101 EUR", "100 EUR"]})
    results = await Runner(target, EvalContext()).run(cases)
    stats = run_metrics(results)["consistency"]
    assert stats["translations"]["verdict"]["pairs"] == 2
    assert stats["translations"]["value"]["rate"] is None
    assert stats["groups"][0]["comparisons"][-1]["reason"] == "unstable_value"
