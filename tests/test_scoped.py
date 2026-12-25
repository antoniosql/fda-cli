import pytest
from pydantic import ValidationError

from fda_cli.assertions import EvalContext, evaluate
from fda_cli.suite.models import NumericSpec
from fda_cli.targets import AgentResponse


async def check(make_case, text, value=100, **scope):
    case = make_case([{"numeric": {"scope": scope, "value": value, "abs_tol": 0.5}}])
    [v] = await evaluate(case, AgentResponse(text, 1), EvalContext())
    return v


async def test_year(make_case):
    # R24 scenario: Only the requested year supplies the value
    text = "Online revenue 2024 was €1,234,567.89. Online revenue 2025 was €900,000.00."
    v = await check(make_case, text, 1234567.89, period="2025", unit="EUR")
    assert v.reason == "value_mismatch" and v.details["matched"] == 900000
    [legacy] = await evaluate(
        make_case([{"numeric": 1234567.89}]), AgentResponse(text, 1), EvalContext()
    )
    assert legacy.status == "pass"


@pytest.mark.parametrize("period", ["Q1 2025", "2025-01"])
async def test_period(make_case, period):
    # R24 scenario: A quarter or a month cannot stand in for a year
    text = f"Revenue {period} was 100 EUR."
    assert (await check(make_case, text, period=period)).status == "pass"
    assert (await check(make_case, text, period="2025")).status == "fail"


async def test_filters(make_case):
    # R24 scenario: A qualifier cannot be borrowed
    scope = dict(metric="revenue", period="2025", filters=["online", "Spain"], unit="EUR")
    v = await check(
        make_case,
        "Online profit Spain 2025 €100; online revenue Italy 2025 €100. "
        "Offline revenue Spain 2025 €100",
        **scope,
    )
    assert v.reason == "scope_missing"
    assert (await check(make_case, "Online revenue Spain 2025", **scope)).reason == "value_missing"
    assert (await check(make_case, "Online revenue SPAIN 2025 €100", **scope)).status == "pass"


@pytest.mark.parametrize(
    ("amount", "unit", "value", "status"),
    [
        ("100,50 €", "EUR", 100, "pass"),
        ("EUR 100.51", "EUR", 100, "fail"),
        ("100.50 USD", "EUR", 100, "fail"),
        ("12%", "%", 12, "pass"),
        ("0.12%", "%", 12, "fail"),
        ("100 million EUR", "EUR", 100, "fail"),
        ("100 million", "", 100, "unclear"),
        ("$100", "USD", 100, "unclear"),
        ("100 US$", "USD", 100, "pass"),
    ],
)
async def test_units(make_case, amount, unit, value, status):
    # R24 scenario: Units and tolerances
    v = await check(make_case, "Revenue was " + amount, value, metric="revenue", unit=unit or None)
    assert v.status == status


async def test_ambiguity(make_case):
    # R24 scenario: Ambiguity cannot earn a pass
    for text in ("2024: 90 and 2025: 100", "2025: 90; 2025: 100", "2025: 1.234"):
        v = await check(make_case, text, period="2025")
        assert v.status == "unclear" and "matched" not in v.details
    for lang, value in [("es-ES", 1234), ("en-US", 1.234)]:
        v = await check(make_case, "2025: 1.234", value, period="2025", locale=lang)
        assert v.details["matched"] == value


@pytest.mark.parametrize(
    "scope",
    [
        {},
        {"unit": " "},
        {"period": "Q5 2025"},
        {"period": "2025-13"},
        {"locale": "de-DE"},
        {"filters": ["a", "A"]},
    ],
)
def test_invalid(scope):
    # R24 scenario: Reject invalid scope before execution
    with pytest.raises(ValidationError):
        NumericSpec(value=100, scope=scope)
    with pytest.raises(ValidationError):
        NumericSpec(value=100, scope={"metric": "sales"}, pick="any")
