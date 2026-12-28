"""R42 scalar checks on synthetic answers, independent of the target or a judge."""

import pytest

from fda_cli.assertions import EvalContext, evaluate
from fda_cli.targets import AgentResponse


async def check(make_case, text, **assertion):
    case = make_case([assertion])
    [verdict] = await evaluate(case, AgentResponse(text, 0), EvalContext())
    assert verdict.kind == next(iter(assertion))
    assert verdict.reason == verdict.details["reason_code"]
    return verdict


@pytest.mark.parametrize(
    ("text", "status"),
    [
        ("10", "pass"),
        ("20.00", "pass"),
        ("The total was 15,50.", "pass"),
        ("20.01", "fail"),
        ("9.9999", "fail"),
        ("-15", "fail"),
        ("-$15", "fail"),
        ("- 15 USD", "fail"),
        ("column_15", "unclear"),
        ("15th", "unclear"),
        (">15", "unclear"),
        ("At least 15", "unclear"),
        ("Menos de 15 EUR", "unclear"),
        ("Unknown", "fail"),
        ("15 or 21", "unclear"),
        ("15. Elsewhere 19.", "unclear"),
        ("15.000", "unclear"),
        ("1,5.00", "unclear"),
        (".15", "unclear"),
        ("15 million", "unclear"),
    ],
)
async def test_range(make_case, text, status):
    # R42 scenario: Inclusive numeric range
    result = await check(make_case, text, numeric_range={"min": 10, "max": 20})
    assert result.status == status


async def test_scoped_range(make_case):
    # R42 scenario: Inclusive numeric range
    spec = {
        "min": -15000,
        "max": -15000,
        "scope": {
            "metric": "profit",
            "period": "2025",
            "unit": "EUR",
            "filters": ["Spain"],
            "locale": "es-ES",
        },
    }
    text = "Profit 2024 Spain €0. Profit 2025 Spain €-15.000."
    result = await check(make_case, text, numeric_range=spec)
    assert result.status == "pass" and result.details["matched"] == -15000
    for wrong in (
        "Profit 2024 Spain €-15.000. Profit 2025 Spain €0.",
        "Profit 2025 Spain -15.000 USD.",
        "Profit 2025 France €-15.000.",
    ):
        assert (await check(make_case, wrong, numeric_range=spec)).status == "fail"


@pytest.mark.parametrize(
    ("text", "status"),
    [
        ("-25%", "pass"),
        ("-25.10%", "pass"),
        ("Revenue did not decrease by 25%", "unclear"),
        ("Las ventas no bajaron un 25%", "unclear"),
        ("−25.08 %", "pass"),
        ("-25\u202f%", "pass"),
        ("-25\u00a0%", "pass"),
        ("Revenue fell by 25%.", "pass"),
        ("Las ventas cayeron un 25 %.", "pass"),
        ("Una caída del 24,95%.", "pass"),
        ("25% decrease", "pass"),
        ("+25%", "fail"),
        ("Sales increased by 25%", "fail"),
        ("-0.25", "fail"),
        ("-0.25%", "fail"),
        ("-25.11%", "fail"),
        ("-25 percentage points", "fail"),
        ("-25 % points", "fail"),
        ("-25% percentage points", "fail"),
        ("Under 25%", "unclear"),
        ("-25 pp", "fail"),
        ("Revenue fell by +25%", "unclear"),
        ("Revenue rose by -25%", "unclear"),
        ("-25% or -20%", "unclear"),
        ("-25%. Down 21%.", "unclear"),
    ],
)
async def test_percentage_change(make_case, text, status):
    # R42 scenario: Signed percentage change
    change = {"from_value": 80, "to_value": 60, "abs_tol": 0.1}
    result = await check(make_case, text, percentage_change=change)
    assert result.details["expected"] == -25
    assert result.status == status


async def test_scoped_direct_change(make_case):
    # R42 scenario: Signed percentage change
    text = "Ventas 2024 cayeron un 5%. Ventas 2025 subieron un 10,050%."
    scope = {"metric": "ventas", "period": "2025", "locale": "es-ES"}
    spec = {"value": 10, "rel_tol": 0.01, "scope": scope}
    result = await check(make_case, text, percentage_change=spec)
    assert result.status == "pass" and result.details["matched"] == 10.05
    wrong = {**spec, "value": -5}
    assert (await check(make_case, text, percentage_change=wrong)).status == "fail"


@pytest.mark.parametrize(
    ("text", "status"),
    [
        ("From 2024-02-29 to 2024-03-31.", "pass"),
        ("Del 2024-02-29 al 2024-03-31.", "pass"),
        ("2024-02-29 – 2024-03-31", "pass"),
        ("2024-02-29 through 2024-03-31", "pass"),
        ("Between 2024-02-29 and 2024-03-31", "pass"),
        ("Entre 2024-02-29 y 2024-03-31.", "pass"),
        ("2024-03-31 to 2024-02-29", "fail"),
        ("2024-02-29", "fail"),
        ("2025-02-29 to 2024-03-31", "fail"),
        ("2024-02-29 to 2024-03-30", "fail"),
        ("2024-02-29 and 2024-03-31", "fail"),
        ("Created 2024-02-29. Updated 2024-03-31", "fail"),
        ("2024-02-29 to\n2024-03-31", "fail"),
        ("2024-02-29 to 2024-03-31; 2024-03-10 to 2024-04-04", "unclear"),
    ],
)
async def test_calendar_interval(make_case, text, status):
    # R42 scenario: Calendar interval
    interval = {"start": "2024-02-29", "end": "2024-03-31"}
    result = await check(make_case, text, date_interval=interval)
    assert result.status == status
    if status == "pass":
        assert result.details["start"] == interval["start"]
        assert result.details["end"] == interval["end"]
