"""Exercise the DAX and Eventhouse wire contracts with local responses (R43)."""

import json
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import Mock

import httpx2 as httpx
import pytest

from fda_cli.fabric import rest_references
from fda_cli.fabric.reference_base import ReferenceFailure
from fda_cli.fabric.rest_references import read_dax, read_kql
from fda_cli.query_catalog import DAXQuery, KQLQuery

DAX = DAXQuery(
    language="dax",
    workspace_id="00000000-0000-4000-8000-000000000001",
    dataset_id="00000000-0000-4000-8000-000000000002",
    scope={"metric": "sales"},
    query='EVALUATE ROW("Total", SUM(Sales[Amount]))',
)
KQL = KQLQuery(
    language="kql",
    server="example.z0.kusto.fabric.microsoft.com",
    database="Sales",
    scope={"metric": "sales"},
    query="Sales | summarize Total=sum(Amount)",
)
HEADER = {"FrameType": "DataSetHeader", "IsProgressive": False, "Version": "v2.0"}
PRIMARY = {
    "FrameType": "DataTable",
    "TableKind": "PrimaryResult",
    "Columns": [{"ColumnName": "Total", "ColumnType": "real"}],
    "Rows": [[152.49]],
}
INFO = {
    "FrameType": "DataTable",
    "TableKind": "QueryCompletionInformation",
    "Columns": [
        {"ColumnName": "Level"},
        {"ColumnName": "EventTypeName"},
        {"ColumnName": "Payload"},
    ],
    "Rows": [[4, "QueryInfo", '{"StatusCode":0}']],
}
END = {"FrameType": "DataSetCompletion", "HasErrors": False, "Cancelled": False}


@pytest.fixture
def endpoint(monkeypatch):
    transport = Mock()
    monkeypatch.setattr(
        httpx.HTTPTransport, "handle_request", httpx.MockTransport(transport).handle_request
    )
    credential = Mock()
    credential.get_token.return_value = SimpleNamespace(token="PRIVATE")
    return transport, credential


def test_dax(endpoint):
    # R43 scenario: DAX scalar
    transport, credential = endpoint
    transport.return_value = httpx.Response(
        200, content=b'{"results":[{"tables":[{"rows":[{"[Total]":942.12345678901234567}]}]}]}'
    )
    assert read_dax(DAX, credential, 15) == Decimal("942.12345678901234567")
    credential.get_token.assert_called_once_with(
        "https://analysis.windows.net/powerbi/api/.default"
    )
    request = transport.call_args.args[0]
    assert request.method == "POST"
    assert str(request.url) == (
        f"https://api.powerbi.com/v1.0/myorg/groups/{DAX.workspace_id}"
        f"/datasets/{DAX.dataset_id}/executeQueries"
    )
    assert request.headers["authorization"] == "Bearer PRIVATE"
    assert 0 < request.extensions["timeout"]["read"] <= 15
    assert json.loads(request.content) == {
        "queries": [{"query": DAX.query}],
        "serializerSettings": {"includeNulls": True},
    }


def test_kql(endpoint):
    # R43 scenario: KQL scalar
    transport, credential = endpoint
    transport.return_value = httpx.Response(200, json=[HEADER, PRIMARY, INFO, END])
    assert read_kql(KQL, credential, 90) == Decimal("152.49")
    credential.get_token.assert_called_once_with("https://kusto.kusto.windows.net/.default")
    request = transport.call_args.args[0]
    assert request.method == "POST"
    assert str(request.url) == f"https://{KQL.server}/v2/rest/query"
    assert request.headers["authorization"] == "Bearer PRIVATE"
    assert request.headers["x-ms-readonly"] == "true"
    body = json.loads(request.content)
    assert body["db"] == KQL.database and body["csl"] == KQL.query
    options = json.loads(body["properties"])["Options"]
    assert options["request_readonly_hardline"] and options["request_readonly"]
    assert options["servertimeout"] == "00:01:30" and options["truncationmaxrecords"] == 2
    assert not options["results_progressive_enabled"]


@pytest.mark.parametrize(
    "issue",
    ["error", "result_error", "table_error", "results", "tables", "rows", "columns", "empty"],
)
def test_invalid_dax(endpoint, issue):
    # R43 scenario: DAX scalar
    table = {"rows": [{"[Total]": 152.49}]}
    result = {"tables": [table]}
    response = {"results": [result]}
    if issue.endswith("error"):
        {"error": response, "result_error": result, "table_error": table}[issue]["error"] = {
            "message": "PRIVATE"
        }
    elif issue == "columns":
        table["rows"][0]["[Other]"] = 1
    elif issue == "empty":
        table["rows"] = []
    else:
        {"results": response, "tables": result, "rows": table}[issue][issue] *= 2
    transport, credential = endpoint
    transport.return_value = httpx.Response(200, json=response)
    with pytest.raises(ReferenceFailure, match="DAX") as caught:
        read_dax(DAX, credential, 5)
    assert "PRIVATE" not in str(caught.value)


@pytest.mark.parametrize(
    "frames",
    [
        [HEADER, PRIMARY],
        [PRIMARY, END],
        [HEADER, PRIMARY, PRIMARY, END],
        [HEADER, {**PRIMARY, "Rows": []}, END],
        [HEADER, {**PRIMARY, "Rows": [[1], [1]]}, END],
        [HEADER, {**PRIMARY, "Rows": [[1, 2]]}, END],
        [HEADER, {**PRIMARY, "Columns": PRIMARY["Columns"] * 2}, END],
        [HEADER, {**PRIMARY, "Columns": [{"ColumnType": "string"}]}, END],
        [HEADER, {**PRIMARY, "Rows": [[None]]}, END],
        [HEADER, PRIMARY, {**END, "Cancelled": True}],
        [HEADER, PRIMARY, {**END, "HasErrors": True}],
        [HEADER, PRIMARY, {**END, "OneApiErrors": [{"message": "PRIVATE"}]}],
        [HEADER, PRIMARY, {**INFO, "Rows": [[4, "QueryInfo", '{"StatusCode":1}']]}, END],
        [HEADER, PRIMARY, {**INFO, "Rows": [[2, "QueryFailure", "PRIVATE"]]}, END],
        [HEADER, PRIMARY, {**INFO, "Columns": [{"ColumnName": "Severity"}], "Rows": [[2]]}, END],
        [HEADER, PRIMARY, {"error": {"message": "PRIVATE"}}, END],
        [{**HEADER, "IsProgressive": True}, PRIMARY, END],
        [HEADER, PRIMARY, {"FrameType": "TableFragment"}, END],
    ],
)
def test_invalid_kql(endpoint, frames):
    # R43 scenario: KQL scalar
    transport, credential = endpoint
    transport.return_value = httpx.Response(200, json=frames)
    with pytest.raises(ReferenceFailure, match="KQL") as caught:
        read_kql(KQL, credential, 5)
    assert "PRIVATE" not in str(caught.value)


@pytest.mark.parametrize(
    "cell", ["null", "true", '"42"', '42,"[Total]":42', "NaN", "Infinity", "1e500"]
)
def test_bad_scalar(endpoint, cell):
    # R43 scenario: Failed reference read
    transport, credential = endpoint
    raw = '{"results":[{"tables":[{"rows":[{"[Total]":' + cell + "}]}]}]}"
    transport.return_value = httpx.Response(200, content=raw)
    with pytest.raises(ReferenceFailure):
        read_dax(DAX, credential, 5)


@pytest.mark.parametrize("read,query", [(read_dax, DAX), (read_kql, KQL)])
@pytest.mark.parametrize(
    "problem", ["auth", "empty", "network", "redirect", "denied", "large", "timeout"]
)
def test_failed_read(endpoint, monkeypatch, read, query, problem):
    # R43 scenario: Failed reference read
    transport, credential = endpoint
    if problem == "auth":
        credential.get_token.side_effect = ValueError("PRIVATE")
    elif problem == "empty":
        credential.get_token.return_value.token = " "
    elif problem == "network":
        transport.side_effect = httpx.ConnectError("PRIVATE")
    elif problem == "redirect":
        transport.return_value = httpx.Response(307, headers={"Location": "https://invalid.test/"})
    elif problem == "denied":
        transport.return_value = httpx.Response(403, content="PRIVATE")
    else:
        if problem == "timeout":
            monkeypatch.setattr(rest_references, "monotonic", Mock(side_effect=[0, 1, 100]))
        else:
            monkeypatch.setattr(rest_references, "_MAX_BYTES", 10)
        payload = (
            {"results": [{"tables": [{"rows": [{"[Total]": 152.49}]}]}]}
            if query is DAX
            else [HEADER, PRIMARY, END]
        )
        transport.return_value = httpx.Response(200, json=payload)
    with pytest.raises(ReferenceFailure) as caught:
        read(query, credential, 5)
    assert "PRIVATE" not in str(caught.value) and query.query not in str(caught.value)
    assert caught.value.__suppress_context__
    assert transport.call_count == (0 if problem in ("auth", "empty") else 1)
