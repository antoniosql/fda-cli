"""Verify the Fabric SQL boundary without a tenant, credentials or ODBC install."""

import sqlite3
import struct
import sys
import traceback
from contextlib import closing
from decimal import Decimal
from unittest.mock import Mock

import pytest

from fda_cli.fabric.reference_base import ReferenceFailure
from fda_cli.fabric.sql_reference import read_sql
from fda_cli.query_catalog import SQLQuery

QUERY = SQLQuery.model_validate(
    {
        "language": "sql",
        "server": "example.datawarehouse.fabric.microsoft.com",
        "database": "Sales",
        "scope": {"metric": "sales", "filters": ["ES"]},
        "query": "SELECT SUM(amount) FROM Orders WHERE market = 'ES'",
    }
)


@pytest.fixture
def provider(monkeypatch):
    driver = Mock()
    monkeypatch.setitem(sys.modules, "pyodbc", driver)
    credential = Mock()
    credential.get_token.return_value.token = "PRIVATE-TOKEN"
    connection = driver.connect.return_value
    cursor = connection.cursor.return_value
    cursor.description = [("sales", Decimal)]
    cursor.fetchmany.return_value = [(Decimal("12345678901234567.89"),)]
    cursor.nextset.return_value = None
    return credential, driver, connection, cursor


def test_sql_scalar(provider):
    # R43 scenario: SQL scalar
    credential, driver, connection, cursor = provider
    assert read_sql(QUERY, credential, 15) == Decimal("12345678901234567.89")
    credential.get_token.assert_called_once_with("https://database.windows.net/.default")
    assert driver.pooling is False
    driver.connect.assert_called_once()
    (dsn,), kwargs = driver.connect.call_args
    assert "Driver={ODBC Driver 18 for SQL Server}" in dsn
    assert "Server=tcp:example.datawarehouse.fabric.microsoft.com,1433" in dsn
    assert "Database={Sales}" in dsn and "ApplicationIntent=ReadOnly" in dsn
    assert "Encrypt=yes" in dsn and "TrustServerCertificate=no" in dsn
    assert "PRIVATE-TOKEN" not in dsn and QUERY.query not in dsn
    encoded = "PRIVATE-TOKEN".encode("utf-16-le")
    assert kwargs["attrs_before"] == {1256: struct.pack("<I", len(encoded)) + encoded}
    assert kwargs["timeout"] == connection.timeout == 15
    assert kwargs["readonly"] and not kwargs["autocommit"]
    cursor.execute.assert_called_once_with(QUERY.query)
    cursor.fetchmany.assert_called_once_with(2)
    cursor.nextset.assert_called_once()
    cursor.close.assert_called_once()
    connection.close.assert_called_once()
    connection.commit.assert_not_called()


def test_query_returns_fresh_scalar_from_local_orders(provider):
    # R43 scenario: SQL scalar
    credential, _, _, cursor = provider
    with closing(sqlite3.connect(":memory:")) as db, closing(db.cursor()) as local:
        db.execute("CREATE TABLE Orders (market TEXT, amount INTEGER)")
        db.executemany("INSERT INTO Orders VALUES (?, ?)", [("ES", 8), ("FR", 25), ("ES", 12)])
        cursor.description = [("sales", int)]
        cursor.execute.side_effect = local.execute
        cursor.fetchmany.side_effect = local.fetchmany
        assert read_sql(QUERY, credential, 10) == 20
        db.execute("INSERT INTO Orders VALUES ('ES', 3)")
        assert read_sql(QUERY, credential, 10) == 23


@pytest.mark.parametrize("clock", [[0, 7], [0, 1, 7], [0, 1, 3, 7]])
def test_sql_deadline(provider, monkeypatch, clock):
    # R43 scenario: Failed reference read
    credential, driver, connection, cursor = provider
    monkeypatch.setattr("fda_cli.fabric.sql_reference.monotonic", Mock(side_effect=clock))
    with pytest.raises(ReferenceFailure):
        read_sql(QUERY, credential, 7)
    if len(clock) == 2:
        driver.connect.assert_not_called()
    else:
        assert driver.connect.call_args.kwargs["timeout"] == 6
        connection.close.assert_called_once()
    if len(clock) == 4:
        assert connection.timeout == 4
        cursor.close.assert_called_once()


@pytest.mark.parametrize(
    ("columns", "rows", "extra"),
    [
        (None, [], False),
        ([("a", int), ("b", int)], [(1, 2)], False),
        ([("a", str)], [("123",)], False),
        ([("a", int)], [], False),
        ([("a", int)], [(1,), (2,)], False),
        ([("a", int)], [(None,)], False),
        ([("a", int)], [(True,)], False),
        ([("a", float)], [(float("inf"),)], False),
        ([("a", Decimal)], [(Decimal("NaN"),)], False),
        ([("a", int)], [(1,)], True),
    ],
)
def test_invalid_sql_result(provider, columns, rows, extra):
    # R43 scenario: Failed reference read
    credential, _, connection, cursor = provider
    cursor.description = columns
    cursor.fetchmany.return_value = rows
    cursor.nextset.return_value = extra
    with pytest.raises(ReferenceFailure):
        read_sql(QUERY, credential, 10)
    if not columns or len(columns) != 1 or columns[0][1] is str:
        cursor.fetchmany.assert_not_called()
    cursor.close.assert_called_once()
    connection.close.assert_called_once()


@pytest.mark.parametrize(
    "stage", ["get_token", "connect", "cursor", "execute", "fetchmany", "nextset", "close"]
)
def test_sql_provider_errors_are_private(provider, stage):
    # R43 scenario: Failed reference read
    credential, driver, connection, cursor = provider
    owner = {"get_token": credential, "connect": driver, "cursor": connection}.get(stage, cursor)
    getattr(owner, stage).side_effect = TimeoutError(f"PRIVATE-TOKEN 987.65 {QUERY.query}")
    with pytest.raises(ReferenceFailure) as exc:
        read_sql(QUERY, credential, 10)
    trace = "".join(traceback.format_exception(exc.value))
    for private in ("PRIVATE-TOKEN", "987.65", QUERY.query):
        assert private not in trace
    if stage not in ("get_token", "connect"):
        connection.close.assert_called_once()
        if stage != "cursor":
            cursor.close.assert_called_once()


def test_missing_driver(monkeypatch):
    # R43 scenario: Failed reference read
    monkeypatch.setitem(sys.modules, "pyodbc", None)
    credential = Mock()
    with pytest.raises(ReferenceFailure, match=r"fda-cli\[sql\]"):
        read_sql(QUERY, credential, 30)
    credential.get_token.assert_not_called()


def test_missing_sql_token(provider):
    # R43 scenario: Failed reference read
    credential, driver, _, _ = provider
    credential.get_token.return_value.token = ""
    with pytest.raises(ReferenceFailure):
        read_sql(QUERY, credential, 30)
    driver.connect.assert_not_called()
