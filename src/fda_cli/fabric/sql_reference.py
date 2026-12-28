"""Read a reviewed Fabric SQL reference using optional pyodbc (R43)."""

from __future__ import annotations

import struct
from contextlib import closing
from decimal import Decimal
from importlib import import_module
from math import ceil
from time import monotonic
from typing import Any

from fda_cli.fabric.reference_base import ReferenceFailure, scalar
from fda_cli.query_catalog import SQLQuery

_SQL_SCOPE = "https://database.windows.net/.default"
_SQL_COPT_SS_ACCESS_TOKEN = 1256


def _remaining(deadline: float) -> int:
    # ODBC expects whole seconds. A timeout of zero would disable the limit.
    remaining = ceil(deadline - monotonic())
    if remaining <= 0:
        raise TimeoutError
    return remaining


def _fetch(connection: Any, statement: str, timeout_s: int) -> object:
    # pyodbc takes the statement timeout from the connection when creating a cursor.
    connection.timeout = timeout_s
    with closing(connection.cursor()) as cursor:
        cursor.execute(statement)
        columns = cursor.description
        # Reject text and binary columns before fetching potentially large values.
        if not columns or len(columns) != 1 or columns[0][1] not in (int, float, Decimal):
            return None
        rows = cursor.fetchmany(2)
        if len(rows) != 1 or len(rows[0]) != 1 or cursor.nextset():
            return None
        return rows[0][0]


def read_sql(query: SQLQuery, credential: Any, timeout_s: int) -> Decimal:
    """Request read-only access. The caller must also restrict the identity's grants."""
    try:
        driver: Any = import_module("pyodbc")
    except Exception:
        raise ReferenceFailure("SQL references require fda-cli[sql] and ODBC Driver 18") from None

    connection_string = (
        "Driver={ODBC Driver 18 for SQL Server};"
        f"Server=tcp:{query.server},1433;Database={{{query.database}}};"
        "Encrypt=yes;TrustServerCertificate=no;ApplicationIntent=ReadOnly;"
        "ConnectRetryCount=0;"
    )
    try:
        # unixODBC can otherwise reuse a connection authenticated as another principal.
        driver.pooling = False
        deadline = monotonic() + timeout_s
        token = credential.get_token(_SQL_SCOPE).token
        if not token.strip():
            raise ValueError("empty SQL access token")
        # The driver expects a byte count and a buffer live until the connection closes.
        encoded = token.encode("utf-16-le")
        buffer = struct.pack("<I", len(encoded)) + encoded
        with closing(
            driver.connect(
                connection_string,
                attrs_before={_SQL_COPT_SS_ACCESS_TOKEN: buffer},
                readonly=True,
                autocommit=False,
                timeout=_remaining(deadline),
            )
        ) as connection:
            value = _fetch(connection, query.query, _remaining(deadline))
        _remaining(deadline)
    except Exception:
        raise ReferenceFailure(
            "cannot read SQL reference. Check ODBC Driver 18, connectivity and read access"
        ) from None
    return scalar(value)
