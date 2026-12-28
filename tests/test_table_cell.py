import pytest

from fda_cli.assertions import EvalContext, evaluate
from fda_cli.assertions.tables import column_values
from fda_cli.targets import AgentResponse

TABLE = """Revenue by market

| Market | 2024 | 2025 |
| :----- | ---: | :--: |
| Spain  | 720.50 | 339.50 |
| France | 339.50 | 720.50 |

Total revenue 720.50
"""


async def check(make_case, text, **overrides):
    params = {"row": "Spain", "column": "2025", "value": 720.50, **overrides}
    case = make_case([{"table_cell": params}])
    [verdict] = await evaluate(case, AgentResponse(text, 1), EvalContext())
    assert verdict.kind == "table_cell" and verdict.reason == verdict.details["reason_code"]
    return verdict


async def test_cell_intersection(make_case):
    # R42 scenario: Bind the correct table cell
    wrong = await check(make_case, TABLE, abs_tol=0.01)
    assert wrong.status == "fail" and wrong.reason == "value_mismatch"
    assert wrong.details["matched"] == 339.50
    assert (await check(make_case, TABLE, row="France")).status == "pass"
    assert (await check(make_case, TABLE, column="2024")).status == "pass"
    assert (await check(make_case, TABLE, row="Fra")).status == "fail"
    assert (await check(make_case, TABLE, column="202")).status == "fail"


async def test_reordered_markdown(make_case):
    # R42 scenario: Bind the correct table cell
    text = "2025 | **ÁREA** | 2024\n----:|:---:|:---\n**€720,49** | _Norte   Grande_ | 0"
    labels = {"row_header": "area", "row": "NORTE GRANDE", "unit": "EUR"}
    assert (await check(make_case, text, **labels, abs_tol=0.011)).status == "pass"
    assert (await check(make_case, text, **labels, abs_tol=0.01)).status == "pass"
    negative = text.replace("€720,49", "-€720,50")
    assert (await check(make_case, negative, **labels, value=-720.50)).status == "pass"
    assert (await check(make_case, negative, **labels)).status == "fail"
    assert (await check(make_case, text, **labels, rel_tol=0.001)).status == "pass"
    assert (await check(make_case, text, **labels, abs_tol=0)).status == "fail"
    assert (await check(make_case, text, row="€720,49", value=720.49)).status == "fail"
    assert (await check(make_case, text, row_header="Market")).status == "fail"


@pytest.mark.parametrize(
    ("cell", "params", "status"),
    [
        ("12.345", {}, "unclear"),
        ("12.345", {"locale": "es-ES"}, "pass"),
        ("12.345", {"locale": "en-US"}, "fail"),
        ("12\u202f345,00 EUR", {"unit": "€"}, "pass"),
        ("US$12,345.00", {"unit": "USD"}, "pass"),
        ("$12345", {"unit": "USD"}, "unclear"),
        ("12345%", {"unit": "%"}, "pass"),
        ("12345 kg", {"unit": "kg"}, "pass"),
        ("12345 USD", {"unit": "EUR"}, "fail"),
        ("12345", {"unit": "EUR"}, "fail"),
        ("12345 million", {}, "unclear"),
        ("12,34,5", {}, "unclear"),
        ("1,2345.00", {}, "unclear"),
        ("1.2345,00", {}, "unclear"),
        ("12345 or 12000", {}, "unclear"),
        ("N/A", {}, "fail"),
        ("", {}, "fail"),
    ],
)
async def test_cell_number(make_case, cell, params, status):
    # R42 scenario: Ambiguous table evidence
    text = f"|Market|Revenue (EUR)|\n|---|---|\n|Spain|{cell}|"
    result = await check(make_case, text, column="Revenue (EUR)", value=12345, **params)
    assert result.status == status
    assert result.details["cell"] == cell


@pytest.mark.parametrize(
    ("text", "reason"),
    [
        (TABLE + "\n" + TABLE, "ambiguous_table"),
        (TABLE.replace("2024", "**2025**"), "ambiguous_column"),
        (TABLE.replace("2024", "market"), "ambiguous_column"),
        (TABLE.replace("France", "_spain_"), "ambiguous_row"),
        ("Market|2025\n---|---\nSpain|720.50\nSpain|200\n-|-", "ambiguous_row"),
        ("Market|2025\n---|---\nSpain|720.50\nSpain|200\n---|---", "ambiguous_row"),
        (TABLE.replace("| 339.50 | 720.50 |", "| 339.50 |"), "ambiguous_width"),
        (TABLE.replace("| :--: |", "|"), "ambiguous_width"),
        ("Spain | 2025 | 720.50", "column_missing"),
        ("Revenue (EUR) in Spain in 2025 was 720.50.", "column_missing"),
    ],
)
async def test_table_selection(make_case, text, reason):
    # R42 scenario: Ambiguous table evidence
    result = await check(make_case, text)
    assert result.reason == reason and "matched" not in result.details
    assert result.status == ("unclear" if reason.startswith("ambiguous_") else "fail")


def test_column_order_and_escaped_pipes():
    # R42 scenario: Exact set and column selection
    table = "|Market|2025|\n|---|---|\n|North \\| East|10|\n|South|20|"
    assert column_values(table, "MARKET") == (["North | East", "South"], None)
    assert column_values("|Market|\n|:--|\n|South|", "market") == (["South"], None)
    assert column_values(table + "\n\n" + TABLE, "Market") == ([], "ambiguous_table")
    assert column_values(table + "\n" + table, "Market") == ([], "ambiguous_table")
