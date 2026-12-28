"""Offline contract for dynamic references."""

from decimal import Decimal

import pytest
from jsonschema import Draft202012Validator
from pydantic import ValidationError

from fda_cli.config import ConfigError
from fda_cli.fabric.reference_base import ReferenceFailure, scalar
from fda_cli.query_catalog import bind_catalog, load_catalog
from fda_cli.suite.models import NumericSpec

CATALOG = """version: 1
agent: sales
environment: test
identity: fixture-reader
visibility: all-markets
queries:
  sales-orders:
    language: sql
    server: fixture.datawarehouse.fabric.microsoft.com
    database: North Warehouse
    query: SELECT COUNT(*) FROM dbo.Orders
    scope: {metric: orders, filters: [online, Spain]}
  budget:
    language: dax
    workspace_id: 00000000-0000-0000-0000-000000000001
    dataset_id: 00000000-0000-0000-0000-000000000002
    query: EVALUATE ROW("Budget", [Budget])
    scope: {metric: budget}
  events:
    language: kql
    server: example.z0.kusto.fabric.microsoft.com
    database: Logs
    query: Events | count
    scope: {metric: events}
"""


def test_query_opt_in():
    # R43 scenario: Explicit opt-in
    ref = {"selection": "query", "source": "orders"}
    spec = {"reference": ref, "scope": {"metric": "orders"}}
    schema = Draft202012Validator(NumericSpec.model_json_schema())
    for field in ("value", "abs_tol", "rel_tol"):
        with pytest.raises(ValidationError, match="finite"):
            NumericSpec.model_validate({**spec, field: float("inf")})
    for valid in (spec, {**spec, "value": 20}, {"value": 17}):
        NumericSpec.model_validate(valid)
        schema.validate(valid)
    for invalid in (
        {"reference": ref},
        {**spec, "pick": "first"},
        {**spec, "reference": {**ref, "as_of": "2025-01-01T00:00:00Z"}},
        {**spec, "reference": {**ref, "query": "SELECT 1"}},
    ):
        with pytest.raises(ValidationError):
            NumericSpec.model_validate(invalid)
        assert not schema.is_valid(invalid)


def test_reference_number():
    # R43 scenario: Failed reference read
    for value in (0, 3.14, Decimal("10.50")):
        assert str(scalar(value)) == str(value)
    for value in (None, True, "", "10", float("nan"), Decimal("Infinity"), Decimal("1e-500")):
        with pytest.raises(ReferenceFailure):
            scalar(value)


@pytest.mark.parametrize(
    ("original", "bad"),
    [
        ("version: 1", "version: true"),
        ("agent: sales", "token: PRIVATE"),
        ("fixture-reader", "'${PRIVATE}'"),
        ("all-markets", "''"),
        ("queries:", "timeout_s: 0\nqueries:"),
        ("queries:", "timeout_s: 121\nqueries:"),
        ("fixture.datawarehouse.fabric.microsoft.com", "PRIVATE.example.org"),
        (
            "fixture.datawarehouse.fabric.microsoft.com",
            "https://PRIVATE@x.database.fabric.microsoft.com",
        ),
        ("North Warehouse", "PRIVATE;User=secret"),
        ("North Warehouse", "'PRIVATE}'"),
        ("North Warehouse", r'"PRIVATE\nvalue"'),
        ("SELECT COUNT(*) FROM dbo.Orders", "SELECT COUNT(*) FROM dbo.Orders; DELETE FROM PRIVATE"),
        ("language: dax", "language: PRIVATE"),
        ("00000000-0000-0000-0000-000000000002", "PRIVATE/path"),
        ("EVALUATE ROW", "PRIVATE ROW"),
        ("example.z0.kusto.fabric.microsoft.com", "example.z0.kusto.fabric.microsoft.com.PRIVATE"),
        ("example.z0.kusto.fabric.microsoft.com", "PRIVATE@other.z0.kusto.fabric.microsoft.com"),
        ("Events | count", ".show PRIVATE"),
        ("metric: events", "metric: '${PRIVATE}'"),
    ],
)
def test_invalid_catalog(write, original, bad):
    # R43 scenario: Offline binding and permissions
    path = write("catalog.yaml", CATALOG.replace(original, bad))
    with pytest.raises(ConfigError) as error:
        load_catalog(path)
    diagnostic = str(error.value)
    assert "catalog.yaml:" in diagnostic and "PRIVATE" not in diagnostic
    assert "dbo.Orders" not in diagnostic


def test_catalog_location(write):
    # R43 scenario: Offline binding and permissions
    path = write("catalog.yaml", CATALOG.replace("example.z0", "bad/path"))
    with pytest.raises(ConfigError, match=r"catalog.yaml:21: invalid queries\.\*\.server"):
        load_catalog(path)


def test_catalog_location_with_inherited_fields(write):
    # R43 scenario: Offline binding and permissions
    path = write(
        "merged.yaml",
        CATALOG.partition("queries:")[0]
        + """queries:
  sales-orders:
    <<: &template
      language: sql
      server: PRIVATE
      database: testdb
      scope: {metric: total}
      query: SELECT 1
""",
    )
    with pytest.raises(ConfigError, match=r"merged.yaml:7: invalid queries\.\*\.server"):
        load_catalog(path)


def test_matching_scope(write, make_case):
    # R43 scenario: Offline binding and permissions
    path = write("catalog.yaml", CATALOG)
    ref = {"selection": "query", "source": "sales-orders"}
    scope = {"metric": "orders", "filters": ["Spain", "online"], "locale": "es-ES"}
    case = make_case([{"numeric": {"scope": scope, "reference": ref}}])
    catalog = bind_catalog(path, [case], None, "test")
    assert catalog.timeout_s == 30 and len(catalog.queries) == 3
    assert not catalog.snapshot
    assert "dbo.Orders" not in repr(catalog)
    with pytest.raises(ConfigError, match="requires --reference-queries"):
        bind_catalog(None, [case], None)
    with pytest.raises(ConfigError, match="environment"):
        bind_catalog(path, [case], None, "another")
    for old, new in [
        ("agent: sales", "agent: another"),
        ("sales-orders:", "other:"),
        ("metric: orders", "metric: sales"),
        ("online, Spain", "online"),
        ("metric: orders", "metric: orders, period: '2025'"),
    ]:
        write("catalog.yaml", CATALOG.replace(old, new))
        with pytest.raises(ConfigError, match=r"numeric\.reference"):
            bind_catalog(path, [case], None)
