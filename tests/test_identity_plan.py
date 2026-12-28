"""Review the caller, shared target, identical questions and unfiltered control offline."""

from pathlib import Path

import pytest

from fda_cli.config import ConfigError, load_config
from fda_cli.identity_plan import bind_plan, load_plan

PLAN = """version: 1
environment: lab
snapshot: private-snapshot
cases: [france-orders, revenue-2025, spain-2025, visible-orders]
profiles:
  private-a:
    agent: sales
    visibility: global
    visible_rows: 19
    auth: {method: cli, config_dir_env: PRIVATE_A}
  private-b:
    agent: spain
    visibility: regional
    visible_rows: 9
    auth: {method: cli, config_dir_env: PRIVATE_B}
control:
  scope: {metric: orders}
"""
SQL = """  language: sql
  server: private.datawarehouse.fabric.microsoft.com
  database: PrivateDB
  query: SELECT COUNT(*) FROM dbo.PrivateOrders
"""
DAX = """  language: dax
  workspace_id: 00000000-0000-0000-0000-000000000001
  dataset_id: 00000000-0000-0000-0000-000000000002
  query: EVALUATE ROW("Rows", COUNTROWS('Private Orders'))
"""
KQL = """  language: kql
  server: private.z0.kusto.fabric.microsoft.com
  database: PrivateDB
  query: PrivateOrders | count
"""
APP = "method: service_principal, prefix: PRIVATE_APP"


def test_existing_lab_offline(write, monkeypatch):
    # R45 scenario: Offline identity plan
    monkeypatch.delenv("FDA_CLI_WORKSPACE_ID", raising=False)
    monkeypatch.delenv("FDA_CLI_SALES_AGENT_ID", raising=False)
    monkeypatch.setattr("fda_cli.auth.make_credential", lambda *_: pytest.fail("unexpected auth"))
    config = Path(__file__).parent / "live/fda-cli.yaml"
    plan = load_plan(write("plan.yaml", PLAN + SQL))
    cases = bind_plan(plan, load_config(config), config)
    assert list(cases) == ["private-a", "private-b"]
    a, b = cases.values()
    assert [c.id for c in a] == [c.id for c in b] == plan.cases
    assert [c.question for c in a] == [c.question for c in b]
    assert a[0].repeat == 3 and b[0].repeat == 1
    assert a[0].expect[0].numeric.value == 5 and b[0].expect[0].numeric.value == 0


def test_same_visibility_and_zero_count(write):
    # R45 scenario: Offline identity plan
    text = PLAN.replace("regional", "global").replace("19", "0").replace("9", "0")
    text = text.replace("method: cli, config_dir_env: PRIVATE_B", APP)
    plan = load_plan(write("plan.yaml", text + SQL))
    assert all(p.visible_rows == 0 for p in plan.profiles.values())


@pytest.mark.parametrize(
    ("before", "after"),
    [
        ("version: 1", "version: true"),
        ("version: 1", "version: 1\nversion: 1"),
        ("environment: lab", "environment: ''"),
        ("private-snapshot", "${PRIVATE}"),
        ("france-orders", "revenue-2025"),
        ("france-orders", "Private ID"),
        ("visible_rows: 9", "visible_rows: -1"),
        ("visible_rows: 9", "visible_rows: true"),
        ("visible_rows: 9", "visible_rows: 9.0"),
        ("regional", "global"),
        ("private-b:", "private-a:"),
        ("private-b:", "private_b:"),
        ("PRIVATE_B", "PRIVATE_A"),
        ("PRIVATE_B", "private/path"),
        ("PRIVATE_B", "'${PRIVATE}'"),
        ("method: cli", "method: default"),
        ("method: cli", "method: cli, PrivateSecret: private-value"),
        ("method: cli, config_dir_env: PRIVATE_A", "method: service_principal"),
        ("method: cli, config_dir_env: PRIVATE_B", APP + ", client_secret: PrivateSecret"),
        ("private-snapshot", "private-snapshot\nPrivateSecret: private-value"),
        ("PrivateDB", "'PrivateDB;Password=PrivateSecret'"),
        ("private.datawarehouse.fabric.microsoft.com", "private.example.com"),
        ("metric: orders", "metric: orders, filters: [PrivateRegion]"),
    ],
)
def test_invalid_plan_diagnostic_is_private(write, before, after):
    # R45 scenario: Offline identity plan
    content = (PLAN + SQL).replace(before, after)
    with pytest.raises(ConfigError) as error:
        load_plan(write("private.yaml", content))
    assert "private" not in str(error.value).lower()


def test_minimum_profiles_and_duplicate_application(write):
    # R45 scenario: Offline identity plan
    first, rest = PLAN.split("  private-b:")
    with pytest.raises(ConfigError):
        load_plan(write("plan.yaml", first + "control:" + rest.split("control:")[1] + SQL))
    both = PLAN.replace("method: cli, config_dir_env: PRIVATE_A", APP).replace(
        "method: cli, config_dir_env: PRIVATE_B", APP
    )
    with pytest.raises(ConfigError, match="duplicate credential"):
        load_plan(write("plan.yaml", both + SQL))


@pytest.mark.parametrize(
    "source",
    [
        SQL,
        SQL.replace("COUNT(*) FROM dbo.PrivateOrders", "count_big(*) AS n FROM [dbo].[Orders];"),
        DAX,
        DAX.split("query:")[0] + "query: EVALUATE {COUNTROWS(Orders)}",
        KQL,
        KQL.replace("count", "summarize rows = count()"),
    ],
)
def test_source_count(write, source):
    # R45 scenario: Unfiltered source controls
    plan = load_plan(write("plan.yaml", PLAN + source))
    assert plan.control.query in source


@pytest.mark.parametrize(
    "source",
    [
        SQL.strip("\n") + " WHERE Country = 'PrivateRegion'",
        SQL.replace("COUNT(*)", "COUNT(DISTINCT id)"),
        SQL.replace("COUNT(*)", "COUNT(1)"),
        SQL.replace("COUNT(*)", "COUNT(amount)"),
        SQL.replace("COUNT(*)", "SUM(total)"),
        SQL.replace("COUNT(*) FROM dbo.PrivateOrders", "1"),
        SQL.strip("\n") + "; SELECT 1",
        DAX.replace("COUNTROWS('Private Orders')", "CALCULATE(COUNTROWS(Orders), [a] = 1)"),
        DAX.replace("COUNTROWS('Private Orders')", "[PrivateMeasure]"),
        KQL.replace("| count", "| where Country == 'PrivateRegion' | count"),
        KQL.replace("| count", "| summarize sum(Price)"),
    ],
)
def test_no_filtered_or_substitute_source(write, source):
    # R45 scenario: Unfiltered source controls
    with pytest.raises(ConfigError) as error:
        load_plan(write("plan.yaml", PLAN + source))
    assert "private" not in str(error.value).lower()


def test_dax_rls_needs_user(write):
    # R45 scenario: Unfiltered source controls
    with pytest.raises(ConfigError, match="DAX"):
        load_plan(
            write("plan.yaml", PLAN.replace("method: cli, config_dir_env: PRIVATE_B", APP) + DAX)
        )


CONFIG = """version: 1
agents:
  sales:
    suites: first
    environments:
      lab: {workspace_id: workspace, data_agent_id: demo}
  spain:
    suites: second
    environments:
      lab: {workspace_id: workspace, data_agent_id: demo}
"""
SUITE = """version: 1
agent: sales
cases:
  - id: orders
    question: Private question?
    expect: [{numeric: 19}]
"""


@pytest.mark.parametrize(
    ("suite_change", "target"),
    [
        (("orders", "missing"), "demo"),
        (("Private question?", "Private  question?"), "demo"),
        (("Private question?", "' '"), "demo"),
        (("expect:", "turns: [Private]\n    expect:"), "demo"),
        (("numeric: 19", "max_latency_s: 2"), "demo"),
        (("numeric: 19", "query_contains: Private"), "demo"),
        (("numeric: 19", "contains: ''"), "demo"),
        (("numeric: 19", "regex: ''"), "demo"),
        (("numeric: 19", "not_contains: Private"), "demo"),
        (("numeric: 19", "numeric: .inf"), "demo"),
        (("numeric: 19", "numeric: 19}, {llm_judge: {}"), "demo"),
        (("numeric: 19", "PrivateKey: 123"), "demo"),
        (
            (
                "numeric: 19",
                "numeric: {scope: {metric: cost}, reference: {source: Private, selection: query}}",
            ),
            "demo",
        ),
        (("19", "9"), "private-item"),
        (("19", "9"), "demo, mcp_url: 'https://private.example.org'"),
    ],
)
def test_incompatible_suites_and_targets(write, suite_change, target):
    # R45 scenario: Offline identity plan
    config = write("config.yaml", CONFIG.replace("demo", target, 1))
    write("first/a.yaml", SUITE)
    write("second/a.yaml", SUITE.replace("sales", "spain").replace(*suite_change))
    plan = load_plan(
        write(
            "plan.yaml",
            PLAN.replace("france-orders, revenue-2025, spain-2025, visible-orders", "orders") + SQL,
        )
    )
    with pytest.raises(ConfigError) as err:
        bind_plan(plan, load_config(config), config)
    assert "private" not in str(err.value).lower()


def test_shared_suite_across_files_in_plan_order(write):
    # R45 scenario: Offline identity plan
    config = write("config.yaml", CONFIG)
    write("first/a.yaml", SUITE)
    write("first/b.yaml", SUITE.replace("orders", "denied").replace("numeric: 19", "refusal: true"))
    plan = load_plan(
        write(
            "plan.yaml",
            PLAN.replace(
                "france-orders, revenue-2025, spain-2025, visible-orders", "denied, orders"
            ).replace("agent: spain", "agent: sales")
            + SQL,
        )
    )
    bound = bind_plan(plan, load_config(config), config)
    assert all([c.id for c in cases] == ["denied", "orders"] for cases in bound.values())
    write("first/c.yaml", SUITE)
    with pytest.raises(ConfigError, match="invalid suites"):
        bind_plan(plan, load_config(config), config)
