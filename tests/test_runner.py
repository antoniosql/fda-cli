import pytest

from fda_cli.assertions import EvalContext
from fda_cli.runner import FatalTargetError, Runner, aggregate
from fda_cli.targets import FakeTarget, TargetError

Q = "What was the total revenue in 2025?"


@pytest.mark.parametrize(
    ("statuses", "policy", "expected"),
    [
        (["pass", "pass", "fail"], "majority", "pass"),
        (["pass", "fail", "fail"], "majority", "fail"),
        (["pass", "fail"], "all", "fail"),
        (["fail", "pass"], "any", "pass"),
        (["error", "error"], "majority", "error"),
        ([], "majority", "not_run"),
    ],
)
def test_aggregate(statuses, policy, expected) -> None:
    assert aggregate(statuses, policy) == expected


async def test_unstable_case_with_majority_passes_and_is_flagged(make_case) -> None:  # R5
    case = make_case([{"contains": ["1.234"]}], repeat=3, policy="majority")
    target = FakeTarget({Q: ["It was €1.234", "It was €1.234", "I am not sure"]})
    [result] = await Runner(target, EvalContext()).run([case])
    assert result.status == "pass"
    assert result.unstable
    assert len(result.attempts) == 3


async def test_budget_exhausted_marks_cases_not_run(make_case) -> None:  # R6 scenario
    cases = [make_case([{"contains": ["x"]}], id=f"c-{i}") for i in range(3)]
    target = FakeTarget({Q: "x"})
    results = await Runner(target, EvalContext(), max_questions=2).run(cases)
    assert sorted(r.status for r in results) == ["not_run", "pass", "pass"]


async def test_fatal_error_stops_the_run(make_case) -> None:  # R4 scenario
    case = make_case([{"contains": ["x"]}])
    target = FakeTarget({Q: TargetError("agent not published", fatal=True)})
    with pytest.raises(FatalTargetError, match="not published"):
        await Runner(target, EvalContext()).run([case])


async def test_non_fatal_error_is_case_error(make_case) -> None:
    case = make_case([{"contains": ["x"]}])
    target = FakeTarget({Q: TargetError("timeout", transient=True)})
    [result] = await Runner(target, EvalContext()).run([case])
    assert result.status == "error"
