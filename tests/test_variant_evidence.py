"""Observed figures and intervals in equivalent questions (R44)."""

import pytest

from fda_cli.assertions import EvalContext
from fda_cli.runner import Runner
from fda_cli.targets import FakeTarget
from fda_cli.variant_evidence import compare_values

NUMERIC = {"numeric": {"scope": {"metric": "sales"}, "value": 100, "abs_tol": 1}}
RANGE = {"numeric_range": {"min": 99, "max": 101}}
PERCENT = {"percentage_change": {"value": -25}}
DATES = {"date_interval": {"start": "2024-02-29", "end": "2024-03-31"}}
CELL = {"table_cell": {"row": "Spain", "column": "Revenue", "value": 100}}
TABLE = "Market | Revenue\n--- | ---\nSpain | "


async def run(make_case, *checks, answers):
    cases = [
        make_case(
            list(checks),
            id=f"variant-{i}",
            question=f"Question {i}?",
            repeat=len(answer) if isinstance(answer, list) else 1,
        )
        for i, answer in enumerate(answers)
    ]
    target = FakeTarget({c.question: a for c, a in zip(cases, answers, strict=True)})
    return await Runner(target, EvalContext()).run(cases)


@pytest.mark.parametrize(
    ("check", "answer", "equivalent", "different"),
    [
        (NUMERIC, "Sales €100", "Sales 100.00 EUR", "Sales 101 EUR"),
        (RANGE, "100", "100,00", "101"),
        (PERCENT, "Down 25%", "Bajó un 25 %", "+25%"),
        (DATES, "2024-02-29 to 2024-03-31", "2024-02-29 al 2024-03-31", "2024-02-28 – 2024-03-31"),
        (CELL, TABLE + "€100", TABLE + "100 EUR", TABLE + "€101"),
    ],
)
async def test_exact_observed_values(make_case, check, answer, equivalent, different):
    # R44 scenario: Distinct answers within tolerance
    a, b, c = await run(make_case, check, answers=[answer, equivalent, different])
    assert compare_values(a, b) == ("match", None)
    assert compare_values(a, c) == compare_values(c, b) == ("different", None)


@pytest.mark.parametrize(
    ("check", "a", "b"),
    [
        (NUMERIC, "Sales EUR 100", "Sales USD 100"),
        (NUMERIC, "Sales 100 GBP", "Sales CAD 101"),
        (RANGE, "GBP 100", "101 CAD"),
        (RANGE, "100%", "100"),
        (CELL, TABLE + "€100", TABLE + "USD 100"),
        (CELL, TABLE + "100", TABLE + "€100"),
    ],
)
async def test_units(make_case, check, a, b):
    # R44 scenario: Distinct answers within tolerance
    cases = await run(make_case, check, answers=[a, b])
    assert compare_values(*cases) == ("unavailable", "different_units")


async def test_complete_value_tuple(make_case):
    # R44 scenario: Distinct answers within tolerance
    cost = {"numeric": {"scope": {"metric": "cost"}, "value": 100, "abs_tol": 2}}
    a, b, c, missing = await run(
        make_case,
        NUMERIC,
        cost,
        answers=[
            "Sales 100. Cost 101.",
            "Cost 101. Sales 100.",
            "Sales 101. Cost 100.",
            "Sales 99.",
        ],
    )
    assert a.status == b.status == c.status == "pass"
    assert compare_values(a, b) == ("match", None)
    assert compare_values(a, c) == ("different", None)
    assert compare_values(a, missing) == ("unavailable", "missing_value")


async def test_only_structured_evidence(make_case):
    # R44 scenario: Distinct answers within tolerance
    cases = await run(
        make_case, {"numeric": 10}, {"contains": "units"}, answers=["10 units", "10 other units"]
    )
    assert compare_values(*cases) == ("not_applicable", None)


async def test_stability_across_repetitions(make_case):
    # R44 scenario: Missing coverage and repetitions
    a, b, varying = await run(make_case, RANGE, answers=["100", ["100", "100.0"], ["100", "101"]])
    assert varying.status == "pass" and not varying.unstable
    assert compare_values(a, b) == ("match", None)
    assert (
        compare_values(a, varying)
        == compare_values(varying, a)
        == (
            "unavailable",
            "unstable_value",
        )
    )


async def test_stable_wrong_values(make_case):
    # R44 scenario: Distinct answers within tolerance
    a, b, c = await run(make_case, RANGE, answers=["88", "88,00", "89"])
    assert a.status == b.status == c.status == "fail"
    assert compare_values(a, b) == ("match", None)
    assert compare_values(a, c) == ("different", None)


@pytest.mark.parametrize(
    ("check", "pattern"),
    [
        (NUMERIC, "Sales {}"),
        (RANGE, "{}"),
        (PERCENT, "Down {}%"),
        (CELL, TABLE + "{}"),
    ],
)
async def test_high_precision_json_evidence(make_case, check, pattern):
    # R44 scenario: Distinct answers within tolerance
    amounts = ("9007199254740993", "9007199254740992", "9007199254740993.00")
    a, b, same = await run(make_case, check, answers=[pattern.format(n) for n in amounts])
    assert compare_values(a, b) == ("different", None)
    assert compare_values(a, same) == ("match", None)


@pytest.mark.parametrize("value", [None, float("nan"), "Infinity", "", "invalid", "1_0", True, []])
async def test_invalid_json_evidence(make_case, value):
    # R44 scenario: Missing coverage and repetitions
    a, b = await run(make_case, RANGE, answers=["100", "100"])
    for case in (a, b):
        case.attempts[0].verdicts[0].details["matched"] = value
    assert compare_values(a, b) == ("unavailable", "missing_value")


@pytest.mark.parametrize("damage", [{"index": 2}, {"scope": None}, {"unit": ["EUR"]}])
async def test_invalid_position_or_unit(make_case, damage):
    # R44 scenario: Missing coverage and repetitions
    a, b = await run(make_case, NUMERIC, answers=["Sales 100", "Sales 100"])
    b.attempts[0].verdicts[0].details.update(damage)
    assert compare_values(a, b) == ("unavailable", "missing_value")


async def test_invalid_interval(make_case):
    # R44 scenario: Missing coverage and repetitions
    answer = "2024-02-30 to 2024-03-31"
    a, b = await run(make_case, DATES, answers=[answer, answer])
    assert compare_values(a, b) == ("unavailable", "missing_value")
