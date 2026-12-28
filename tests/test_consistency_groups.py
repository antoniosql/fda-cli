"""Verify R44 group validation against complete suites without authenticating."""

import pytest

from fda_cli.cli import main
from fda_cli.suite.groups import group_error
from fda_cli.suite.loader import load_suites

TOTAL = """numeric:
          value: 81944.50
          abs_tol: 0.01
          scope: {metric: revenue, period: "2025", unit: EUR, filters: [Spain, online]}"""


def variant(case_id, language, question, check=TOTAL, *, agent="sales", extra=""):
    return f"""version: 1
agent: {agent}
cases:
  - id: {case_id}
    question: "{question}"
    consistency: {{group: yearly-revenue, language: {language}}}
    tags: [{case_id}]
    expect:
      - {check}
{extra}"""


def test_complete_group_before_selection(write, tmp_path):
    # R44 scenario: Reviewed groups and offline validation
    write("a.yaml", variant("first", "en", "Annual revenue?", extra="    repeat: 3"))
    write("b.yaml", variant("second", "EN-gb", "Revenue total?", extra="    severity: critical"))
    spanish = TOTAL.replace("revenue", "ingresos").replace("Spain, online", "España, web")
    spanish = spanish.replace("unit: EUR", "unit: '€', locale: es-ES")
    write("c.yaml", variant("third", "es-ES", "¿Ingresos anuales?", spanish))
    result = load_suites([tmp_path])
    assert result.ok, result.problems
    assert group_error(result.cases) is None
    assert [case.repeat for case in result.cases] == [3, 1, 1]
    for filters in ({"tags": ["second"]}, {"severities": ["critical"]}):
        selected = load_suites([tmp_path], **filters)
        assert selected.ok and [case.id for case in selected.cases] == ["second"]


def test_groups_are_explicit_and_agent_local(write, tmp_path):
    # R44 scenario: Reviewed groups and offline validation
    first = variant("first", "en", "Annual revenue?")
    write("a.yaml", first)
    write("b.yaml", variant("second", "es", "¿Ingresos?", agent="finance"))
    alt = variant("first-alt", "en", "Revenue total?")
    write("other.yaml", "\n".join(line for line in alt.splitlines() if "consistency" not in line))
    result = load_suites([tmp_path], agent="sales")
    assert len(result.problems) == 2
    assert all("at least two" in p.message for p in result.problems)
    write("c.yaml", variant("peer", "en", "Revenue total?"))
    write("d.yaml", variant("third", "en", "Amount?", agent="finance"))
    result = load_suites([tmp_path], agent="sales")
    assert result.ok and len(result.cases) == 3
    assert next(c for c in result.cases if c.id == "first-alt").consistency is None


@pytest.mark.parametrize(
    "bad",
    [
        variant("second", "en", "  PRIVATE   REVENUE?  "),
        variant("second", "en", "    "),
        variant("second", "es", "¿Total?", TOTAL.replace("81944.50", "99999.05")),
        variant("second", "en", "Total?", TOTAL.replace("0.01", "0.05")),
        variant("second", "es", "¿Total?", TOTAL.replace("2025", "2024")),
        variant("second", "es", "¿Total?", TOTAL.replace("EUR", "USD")),
        variant("second", "es", "¿Total?", TOTAL.replace("Spain, online", "España")),
        variant("second", "EN-US", "Total?", TOTAL.replace("Spain", "France")),
        variant("second", "en", "Total?", TOTAL.replace("revenue", "profit")),
        variant("second", "en", "Total?", "numeric: 81944.50"),
        variant("second", "en", "Total?", "contains: [PRIVATE]"),
        variant("second", "en", "Total?", extra="    source: warehouse:PRIVATE"),
        variant("second", "en", "Total?", extra="    policy: any"),
    ],
)
def test_offline_error_even_when_filtered(bad, write, tmp_path, monkeypatch, capsys):
    # R44 scenario: Reviewed groups and offline validation
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(
        "fda_cli.auth.make_credential", lambda method: pytest.fail("unexpected auth")
    )
    write(
        "fda-cli.yaml",
        "version: 1\nagents:\n  sales:\n    suites: suites\n"
        "    environments:\n      local: {workspace_id: workspace, data_agent_id: demo}\n",
    )
    write("suites/a.yaml", variant("first", "en", "Private revenue?"))
    write("suites/b.yaml", bad)
    for command in (["validate"], ["run", "--agent", "sales", "--env", "local", "--tags", "first"]):
        assert main(command) == 2
        err = capsys.readouterr().err
        assert "b.yaml:6: cases.0.consistency" in err
        assert all(private not in err for private in ("PRIVATE", "81944", "99999"))


def test_multiple_languages_check_local_labels_and_order(write, tmp_path):
    # R44 scenario: Reviewed groups and offline validation
    write("a.yaml", variant("first", "en", "Revenue?"))
    write("b.yaml", variant("second", "es-MX", "¿Ingresos?", TOTAL.replace("revenue", "ingresos")))
    write("c.yaml", variant("third", "es", "¿Beneficios?", TOTAL.replace("revenue", "beneficios")))
    result = load_suites([tmp_path])
    assert len(result.problems) == 1
    assert result.problems[0].file.endswith("c.yaml")
    assert "expect.0.numeric" in result.problems[0].message
    assert (
        group_error(result.cases) == "expect.0.numeric is incompatible with the consistency group"
    )
    write("b.yaml", variant("second", "es", "¿Ingresos?", "contains: EUR\n      - " + TOTAL))
    write("c.yaml", variant("third", "es", "¿Total?", TOTAL + "\n      - contains: EUR"))
    write("a.yaml", variant("first", "en", "Revenue?", TOTAL + "\n      - contains: EUR"))
    result = load_suites([tmp_path])
    assert len(result.problems) == 1 and "same order" in result.problems[0].message


@pytest.mark.parametrize("selection", ["latest", "query"])
def test_reference_scope_must_match(write, tmp_path, selection):
    # R44 scenario: Reviewed groups and offline validation
    ref = TOTAL + f"\n          reference: {{source: finance, selection: {selection}}}"
    write("a.yaml", variant("first", "en", "Revenue?", ref))
    spanish = ref.replace("Spain, online", "online, Spain").replace(
        "unit: EUR", "unit: EUR, locale: es-ES"
    )
    write("b.yaml", variant("second", "es", "¿Ingresos?", spanish))
    assert load_suites([tmp_path]).ok
    for before, after in (
        ("revenue", "ingresos"),
        ("Spain", "España"),
        ("unit: EUR", "unit: '€'"),
        ("finance", "other"),
        (selection, "original"),
    ):
        write("b.yaml", variant("second", "es", "¿Ingresos?", spanish.replace(before, after)))
        assert not load_suites([tmp_path]).ok


@pytest.mark.parametrize(
    ("left", "right", "valid"),
    [
        ("numeric_range: {min: 1, max: 2}", "numeric_range: {min: 1, max: 3}", False),
        (
            "percentage_change: {value: 20}",
            "percentage_change: {from_value: 10, to_value: 12}",
            True,
        ),
        (
            "percentage_change: {value: 20}",
            "percentage_change: {value: 20, scope: {unit: '%'}}",
            True,
        ),
        (
            "percentage_change: {value: 20, scope: {metric: Sales}}",
            "percentage_change: {value: 20, scope: {metric: Ventas, unit: '%'}}",
            True,
        ),
        (
            "percentage_change: {value: 20, scope: {period: '2025'}}",
            "percentage_change: {value: 20, scope: {period: '2024', unit: '%'}}",
            False,
        ),
        ("percentage_change: {value: 20}", "percentage_change: {value: -20}", False),
        (
            "table_cell: {row: Spain, column: Sales, value: 4}",
            "table_cell: {row: España, column: Ventas, value: 4}",
            True,
        ),
        (
            "table_cell: {row: Spain, column: '2025', value: 4}",
            "table_cell: {row: España, column: '2024', value: 4}",
            False,
        ),
        (
            "table_cell: {row: Spain, column: Sales 2025, value: 4}",
            "table_cell: {row: España, column: Ventas 2024, value: 4}",
            False,
        ),
        (
            "table_cell: {row: Spain, column: Sales (EUR), value: 4}",
            "table_cell: {row: España, column: Ventas (USD), value: 4}",
            False,
        ),
        (
            "table_cell: {row: Spain, column: Sales (EUR), value: 4}",
            "table_cell: {row: España, column: Ventas (€), value: 4}",
            True,
        ),
        (
            "table_cell: {row: Spain (2025), column: Sales, value: 4}",
            "table_cell: {row: España, column: Ventas, value: 4}",
            False,
        ),
        (
            "table_cell: {row: Spain, column: Sales, row_header: Market 2025, value: 4}",
            "table_cell: {row: España, column: Ventas, row_header: Mercado 2024, value: 4}",
            False,
        ),
        (
            "table_cell: {row: ABC2024, column: Sales (2025), value: 4}",
            "table_cell: {row: XYZ2023, column: Ventas 2025, value: 4}",
            True,
        ),
        (
            "date_interval: {start: 2025-01-01, end: 2025-02-28}",
            "date_interval: {start: 2025-01-01, end: 2025-03-01}",
            False,
        ),
        ("ranking: [Spain, Italy]", "ranking: [España, Italia]", True),
        ("contains: [revenue]", "contains: [ingresos]", True),
    ],
)
def test_local_wording_and_analytical_targets(write, tmp_path, left, right, valid):
    # R44 scenario: Reviewed groups and offline validation
    write("a.yaml", variant("first", "en", "Sales?", left))
    write("b.yaml", variant("second", "es", "¿Ventas?", right))
    result = load_suites([tmp_path])
    assert result.ok is valid, result.problems


@pytest.mark.parametrize(
    ("left", "right", "valid"),
    [
        (
            "table_cell: {row: Spain, column: Sales, value: 4}",
            "table_cell: {row: Spain, column: Profit, value: 4}",
            False,
        ),
        ("set: [Spain, Italy]", "set: [ITALY, SPAIN]", True),
        ("ranking: [Spain, Italy]", "ranking: [Italy, Spain]", False),
        ("refusal: false", "refusal: true", False),
    ],
)
def test_same_language_targets(write, tmp_path, left, right, valid):
    # R44 scenario: Reviewed groups and offline validation
    write("a.yaml", variant("first", "en-GB", "Sales?", left))
    write("b.yaml", variant("second", "en-US", "Sales figures?", right))
    result = load_suites([tmp_path])
    assert result.ok is valid, result.problems
