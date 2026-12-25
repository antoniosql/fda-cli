import pytest

from fda_cli.assertions import EvalContext
from fda_cli.assertions.numeric import check_numeric, extract_numbers
from fda_cli.targets import AgentResponse


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("19.968.887,95 €", 19968887.95),  # es-ES
        ("19,968,887.95 USD", 19968887.95),  # en-US
        ("Total: 1 234,5", 234.5),  # plain spaces split tokens on purpose
        ("−12,5 %", -12.5),
        ("2025", 2025.0),
    ],
)
def test_extract_numbers(text: str, expected: float) -> None:
    assert expected in extract_numbers(text)


def test_ambiguous_three_digits_keeps_both_readings() -> None:
    assert set(extract_numbers("1.234")) == {1234.0, 1.234}
    assert set(extract_numbers("1,234")) == {1234.0, 1.234}


def test_spec_scenario_es_format_passes(make_case) -> None:  # R9 scenario
    case = make_case([{"numeric": {"value": 19968887.95, "rel_tol": 0.001}}])
    resp = AgentResponse(text="Revenue was 19.968.887,95 €", latency_s=1.0)
    verdict = check_numeric(case.expect[0].params, case, resp, EvalContext())
    assert verdict.status == "pass"


def test_numeric_fails_outside_tolerance(make_case) -> None:
    case = make_case([{"numeric": {"value": 100, "abs_tol": 1}}])
    resp = AgentResponse(text="The total is 103", latency_s=1.0)
    verdict = check_numeric(case.expect[0].params, case, resp, EvalContext())
    assert verdict.status == "fail"
    assert verdict.details["closest"] == 103


def test_numeric_without_numbers_fails(make_case) -> None:
    case = make_case([{"numeric": 5}])
    resp = AgentResponse(text="There is no data", latency_s=1.0)
    assert check_numeric(case.expect[0].params, case, resp, EvalContext()).status == "fail"
