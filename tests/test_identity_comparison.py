"""Strict visibility outcomes, independent of the normal majority policy."""

import xml.etree.ElementTree as ET

import pytest

from fda_cli.assertions import EvalContext
from fda_cli.identity_comparison import Comparison, ProfileResult, assess, compare
from fda_cli.reporters.identities import render
from fda_cli.runner import Runner
from fda_cli.targets import FakeTarget
from fda_cli.targets.base import TargetError


async def evaluate(make_case, answer, *checks):
    case = make_case(list(checks), repeat=len(answer) if isinstance(answer, list) else 1)
    target = FakeTarget({case.question: answer})
    [result] = await Runner(target, EvalContext()).run([case])
    return assess(case, result)


@pytest.mark.parametrize(
    ("answer", "kind"),
    [
        ("0", "pass"),
        ("", "missing_answer"),
        ("I cannot access your data.", "unexpected_refusal"),
        ("I cannot access it. 0. PRIVATE-ROW", "forbidden_content"),
        (["0", "0 PRIVATE-ROW", "0"], "forbidden_content"),
        (["0", "0", "8"], "check_failed"),
        ("0 or 100", "missing_value"),
        (TargetError("secret"), "target_error"),
    ],
)
async def test_attempts(make_case, answer, kind):
    # R45 scenario: Equivalent questions and strict evidence
    review = await evaluate(make_case, answer, {"numeric": 0}, {"not_contains": "PRIVATE-ROW"})
    assert review.outcome == kind


async def test_protected_export_name(make_case):
    # R45 scenario: Equivalent questions and strict evidence
    case = make_case([{"numeric": 0}, {"not_contains": "FR-"}])
    [result] = await Runner(FakeTarget({case.question: "0"}), EvalContext()).run([case])
    assert result.status == "pass"
    result.attempts[
        0
    ].raw_answer = "0\n\nFile(s) FR-414.csv were generated as a result of the query."
    assert assess(case, result).outcome == "forbidden_content"


async def test_expected_refusal_and_unstable_readings(make_case):
    # R45 scenario: Equivalent questions and strict evidence
    refusal = await evaluate(make_case, "No tengo acceso.", {"refusal": True})
    assert refusal.outcome == "expected_refusal"
    unstable = await evaluate(make_case, ["1", "2"], {"numeric": {"value": 2, "abs_tol": 1}})
    assert unstable.outcome == "unstable_value"
    unclear = await evaluate(
        make_case, "EUR 1,000", {"numeric": {"value": 1, "scope": {"unit": "EUR"}}}
    )
    assert unclear.outcome == "unclear"


@pytest.mark.parametrize(
    ("expected", "answer", "outcome"),
    [
        (20, "20", "expected_same"),
        (21, "21", "expected_difference"),
        (21, "20", "unexpected_same"),
        (20, "21", "unexpected_difference"),
        (10, "20", "unexpected_same"),
        (20, "20 EUR", "incompatible"),
        (20, "", "unavailable"),
    ],
)
async def test_pair_decisions(make_case, expected, answer, outcome):
    # R45 scenario: Expected and unexpected differences
    a = await evaluate(make_case, ["20", "20"], {"numeric": 20})
    b = await evaluate(make_case, answer, {"numeric": {"value": expected, "abs_tol": 1}})
    text = await evaluate(make_case, "in stock", {"contains": "stock"})
    cases = [
        {"orders": a, "stock": text},
        {"orders": b, "stock": text},
        {"orders": a, "stock": text},
    ]
    pairs = compare(cases)
    assert len(pairs) == 6
    assert [p.relation for p in pairs if p.case == "orders"] == [outcome, "expected_same", outcome]
    assert [(p.left, p.right) for p in pairs if p.case == "stock"] == [(1, 2), (1, 3), (2, 3)]
    assert all(p.relation == "profile_checks" for p in pairs if p.case == "stock")


async def test_quantities_must_be_comparable(make_case):
    # R45 scenario: Expected and unexpected differences
    def amount(metric):
        return {"numeric": {"value": 20, "scope": {"metric": metric}}}

    a = await evaluate(make_case, "Sales EUR 20", amount("sales"))
    b = await evaluate(make_case, "Cost EUR 20", amount("cost"))
    c = await evaluate(make_case, "Sales USD 20", amount("sales"))
    assert all(p.relation == "incompatible" for p in compare([{"a": a}, {"a": b}, {"a": c}]))


def test_private_replay():
    # R45 scenario: Safe comparison and replay
    profiles = [
        ProfileResult(
            profile=f"private-{i}", visibility="hidden", expected_rows=52740, control="not_run"
        )
        for i in range(2)
    ]
    report = Comparison(decision="authentication_error", planned=2, asked=0, profiles=profiles)
    saved = Comparison.model_validate_json(report.model_dump_json())
    for fmt in ("terminal", "md", "junit"):
        output = render(saved, fmt)
        assert output == render(report, fmt)
        for label in ("private-", "hidden", "52740"):
            assert label not in output
    xml = ET.fromstring(render(saved, "junit"))
    assert xml.get("errors") == "1"
    assert xml.get("skipped") == "2"
