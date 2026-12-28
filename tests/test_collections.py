import pytest

from fda_cli.assertions import EvalContext, evaluate
from fda_cli.targets import AgentResponse


async def check(make_case, kind, expected, answer):
    case = make_case([{kind: expected}])
    ctx = EvalContext()
    [verdict] = await evaluate(case, AgentResponse(answer, 0), ctx)
    assert ctx.judge_calls == 0
    assert verdict.kind == kind and verdict.reason == verdict.details["reason_code"]
    return verdict


@pytest.mark.parametrize(
    ("answer", "expected"),
    [
        ("Sales leaders:\n1. **SPAIN**\n2. _Fránce_\n3. Italy", "pass"),
        ("- Spain\n- France\n- Italy", "pass"),
        ("Spain, France, Italy", "pass"),
        ('[\n"Spain", "France", "Italy"\n]', "pass"),
        ("France, Spain, Italy", "fail"),
        ("Spain, France", "fail"),
        ("Spain, France, France, Italy", "fail"),
        ("Spain, France, Italy, Portugal", "fail"),
        ("- Spain\n- France\n- Italy\n- ", "fail"),
        ("1) Spain\n3) France\n4) Italy", "fail"),
        ("1. Spain\n1. France\n2. Italy", "fail"),
        ("2. Spain\n1. France\n3. Italy", "fail"),
        ("Spain, France, Italy\nItaly, France, Spain", "unclear"),
        ("1. Spain\n2. France\n3. Italy\n\n- Italy\n- France", "unclear"),
        ('["Spain","France","Italy"]\n["Italy","Spain"]', "unclear"),
    ],
)
async def test_ranking(make_case, answer, expected):
    # R42 scenario: Incorrect ranking
    verdict = await check(make_case, "ranking", ["Spain", "France", "Italy"], answer)
    assert verdict.status == expected


@pytest.mark.parametrize(
    ("expected", "answer", "status"),
    [
        (["Spain", "France"], "France, Spain", "pass"),
        (["New York", "México"], "* MEXICO\n* New   York", "pass"),
        (["France", "A, B"], '["A, B","France"]', "pass"),
        (["Spain", "France"], "France, mainland Spain", "fail"),
        (["Spain", "France"], "France, Spain, SPÁIN", "fail"),
        (["Spain", "France"], "France, Spain, Italy", "fail"),
        (["Spain", "France"], "France", "fail"),
        (["Spain"], '["Spain", 1]', "fail"),
        (["Spain"], r'["\ud800"]', "fail"),
        ([], "[]", "pass"),
        ([], "", "fail"),
        ([], '[""]', "fail"),
        ([], "No results.", "fail"),
    ],
)
async def test_set(make_case, expected, answer, status):
    # R42 scenario: Exact set and column selection
    assert (await check(make_case, "set", expected, answer)).status == status


async def test_column_selection(make_case):
    # R42 scenario: Exact set and column selection
    table = "| Previous | Market |\n| --- | --- |\n| Spain | France |\n| France | Spain |"
    expected = {"column": "market", "values": ["Spain", "France"]}
    ranking = await check(make_case, "ranking", expected, table)
    assert ranking.status == "fail" and ranking.reason == "order_mismatch"
    assert ranking.details["values"] == ["France", "Spain"]
    assert (await check(make_case, "set", expected, table)).status == "pass"
    assert (
        await check(make_case, "ranking", {**expected, "column": "Previous"}, table)
    ).status == "pass"
    duplicated = table.replace("Previous", "Márket")
    for kind in ("ranking", "set"):
        assert (await check(make_case, kind, expected, "Spain, France")).status == "fail"
        assert (await check(make_case, kind, expected, duplicated)).status == "unclear"
        assert (await check(make_case, kind, expected, f"{table}\n\n{table}")).status == "unclear"
