"""Offline statement shapes for reviewed dynamic reference catalogs."""

import pytest

from fda_cli.fabric.read_only import validate_statement


@pytest.mark.parametrize(
    ("language", "statement"),
    [
        ("sql", "SELECT 1"),
        ("sql", "SELECT Amount FROM dbo.Orders WHERE OrderId = 1001"),
        ("sql", "select COUNT(*) from [sales].[Order History];"),
        ("sql", 'SELECT COUNT(DISTINCT "Order Id") FROM Sales WHERE Qty > -2.5'),
        (
            "sql",
            " SELECT SUM(o.[Amount]) AS [Total] FROM dbo.Orders AS o\n"
            "WHERE o.Market = N'O''Brien' AND o.[Date] >= '2025-01-01' ",
        ),
        ("sql", "SELECT MAX([a]]b]) FROM [Update] WHERE Region = 'North; South'"),
        ("dax", """EVALUATE ROW("Amount", SUM('Orders'[Amount]))"""),
        ("dax", """EVALUATE ROW("Order ""count"" total", COUNTROWS('O''Brien orders'))"""),
        ("dax", "evaluate { [Net revenue] }"),
        (
            "dax",
            """EVALUATE ROW("Amount", CALCULATE(SUM('Sales'[Amount]),
               'Market'[Country] = "España", Sales[Day] >= DATE(2025, 1, 1)))""",
        ),
        ("kql", "Orders | count"),
        ("kql", "Orders | where Country == 'Spain' | summarize sum(Amount)"),
        (
            "kql",
            """['Sales orders'] | where Country == "Spain" and Units > 0
               | where Day >= datetime(2025-01-01)
               | summarize Amount = sum(['Amount EUR'])""",
        ),
        ("kql", "Orders | where Day < datetime(2026-01-01T00:00:00Z) | summarize count()"),
    ],
)
def test_read_only_statements(language, statement):
    # R43 scenario: Read-only statements
    assert validate_statement(language, statement) is None


@pytest.mark.parametrize(
    ("language", "statement"),
    [
        ("unknown", "SELECT 1"),
        ("sql", " \t\n"),
        ("sql", "SELECT SUM(Amount) INTO Copy FROM Orders"),
        ("sql", "SELECT SUM(Amount) FROM Warehouse.dbo.Orders"),
        ("sql", "SELECT COUNT(*) FROM [Linked].[Database].[dbo].[Orders]"),
        ("sql", "SELECT Amount FROM dbo..Orders"),
        ("sql", "SELECT SUM(Amount) FROM OPENQUERY(remote, 'SELECT * FROM Orders')"),
        ("sql", "SELECT * FROM OPENROWSET('private')"),
        ("sql", "SELECT dbo.udf(Amount) FROM Orders"),
        ("sql", "SELECT 1 UPDATE Orders SET Amount = 0"),
        ("sql", "SELECT 1; SELECT 2"),
        ("sql", "SELECT 1\nGO\nDELETE FROM Orders"),
        ("sql", "EXEC dbo.proc"),
        ("sql", "SELECT COUNT(*) FROM Orders WHERE Owner = '${SECRET}'"),
        ("sql", "SELECT COUNT(*) FROM Orders WHERE Owner = 'unclosed"),
        ("sql", "SELECT COUNT(*) FROM Orders WHERE Owner = ?"),
        ("sql", "SELECT COUNT(*) FROM Orders /*private*/"),
        ("sql", "SELECT 1 --private"),
        ("sql", "SELECT 1\x00"),
        ("sql", "SELECT 1 FROM Orders UNION SELECT 2"),
        ("dax", 'EVALUATE ROW("x", 1) EVALUATE ROW("x", 2)'),
        ("dax", "EVALUATE { [A] }; EVALUATE { [B] }"),
        ("dax", "DEFINE MEASURE Orders[A] = 1 EVALUATE { [A] }"),
        ("dax", 'EVALUATE ROW("x", EXTERNALMEASURE("x", DOUBLE, "remote"))'),
        ("dax", 'EVALUATE ROW("x", [A]) // private'),
        ("dax", """EVALUATE ROW("x", [A]) /*private*/"""),
        ("dax", """EVALUATE ROW("x", SUM('Orders'[Amount])) --private"""),
        ("kql", ".show databases"),
        ("kql", ".set-or-append Copy <| Orders | count"),
        ("kql", "Orders | count; .clear table Orders data"),
        ("kql", "Orders | count; Orders | count"),
        ("kql", "Orders | where Country == '${SECRET}' | count"),
        ("kql", "Orders | evaluate python() | count"),
        ("kql", "Orders | invoke external_function() | count"),
        ("kql", "cluster('remote').database('remote').Orders | count"),
        ("kql", "external_table('Orders') | count"),
        ("kql", "Orders | count //private"),
        ("kql", "Orders | summarize sum(Amount) by Region"),
        ("kql", "Orders | where Country == 'private\\' | count"),
        ("kql", "[not a quoted name] | count"),
    ],
)
def test_unsupported_statement(language, statement):
    # R43 scenario: Read-only statements
    with pytest.raises(ValueError) as error:
        validate_statement(language, statement)
    assert str(error.value) == "expected one supported read-only reference query"
