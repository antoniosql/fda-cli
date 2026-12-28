"""R11 adapter fixtures. No resource is ever opened or executed."""

import json
from pathlib import Path

import pytest
from mcp import types

from fda_cli.targets._mcp_queries import answer_and_steps
from fda_cli.targets.base import Step
from fda_cli.targets.mcp_remote import _answer_text

EXPORT = json.loads((Path(__file__).parent / "fixtures/fabric_csv.json").read_text("utf8"))


def resource(uri="file:///query-1.dax", media="text/x-dax", text="EVALUATE PrivateOrders"):
    return {
        "type": "resource",
        "resource": {
            "uri": uri,
            "mimeType": media,
            "text": text,
            "_meta": {"title": "Query 1"},
        },
        "annotations": {"audience": ["user"]},
    }


def result(*content, data=None):
    return types.CallToolResult.model_validate({"content": content, "structuredContent": data})


def test_fabric_multiple_queries_mixed_with_csv():
    # R11 scenario: Embedded and structured queries
    # R33 scenario: Matching CSV attachment
    first = resource()
    second = resource("file:///query-2.dax", text="EVALUATE Other")
    response = result(*EXPORT["content"], first, second, first, data=EXPORT["structuredContent"])
    text, steps = answer_and_steps(response)
    assert _answer_text(text, response) == "19"
    assert steps == (
        Step("query", "EVALUATE PrivateOrders", "dax"),
        Step("query", "EVALUATE Other", "dax"),
    )
    assert "PrivateOrders" not in repr(steps)
    assert answer_and_steps(result(*EXPORT["content"], data=EXPORT["structuredContent"]))[1] is None


@pytest.mark.parametrize(
    ("name", "mime", "language"),
    [
        ("query-1.sql", "text/x-sql", "sql"),
        ("query-2.SQL", "application/sql; charset=utf-8", "sql"),
        ("query-3.sql", "TEXT/SQL", "sql"),
        ("query-4.kql", "text/x-kql", "kql"),
        ("query-5.kql", "text/kql", "kql"),
        ("query-6%2Edax", "text/x-dax; charset=utf-8", "dax"),
    ],
)
def test_typed_embedded_resources(name, mime, language):
    # R11 scenario: Embedded and structured queries
    response = result(resource("file:///" + name, mime, "PRIVATE"))
    assert answer_and_steps(response) == ("", (Step("query", "PRIVATE", language),))


@pytest.mark.parametrize(
    "bad",
    [
        resource("https://example.invalid/query-2.dax"),
        resource("file://host/query-2.dax"),
        resource("file:///other/query-2.dax"),
        resource("file:///query-2.dax?secret=PRIVATE"),
        resource("file:///query-2.dax", "text/csv"),
        resource("file:///query-2.kql", "application/sql"),
        resource("file:///query-2.sql", "text/plain"),
        resource("file:///query-2.dax", text="\n\t"),
        resource("file:///query-2.dax", text="abc\0def"),
        {
            "type": "resource",
            "resource": {"uri": "file:///query-2.sql", "mimeType": "text/sql", "blob": "YWJj"},
        },
        {
            "type": "resource_link",
            "uri": "file:///query-2.kql",
            "name": "Query 2",
            "mimeType": "text/x-kql",
        },
    ],
)
def test_never_grade_partial_or_untrusted_attachments(bad):
    # R11 scenario: Missing or incomplete evidence
    answer = {"type": "text", "text": "Orders"}
    assert answer_and_steps(result(answer, bad)) == ("Orders", None)
    assert answer_and_steps(result(answer, resource(), bad)) == ("Orders", None)


def test_two_different_contents_for_the_same_attachment():
    # R11 scenario: Missing or incomplete evidence
    response = result(resource(), resource(text="Conflicting"))
    assert answer_and_steps(response) == ("", None)


@pytest.mark.parametrize(
    "record",
    [
        {"kind": "query", "content": "SELECT 1", "language": "SQL"},
        {"type": "query", "query": "SELECT 1", "language": "sql"},
        {"kind": "query", "text": "SELECT 1", "language": "sql"},
    ],
)
def test_structured_trace_and_serialised_copy(record):
    # R11 scenario: Embedded and structured queries
    trace = {
        "steps": [{"kind": "plan", "content": "PRIVATE"}, record],
        "answer": "19",
        "secret": "PRIVATE",
    }
    copied = {"type": "text", "text": json.dumps(trace, indent=2)}
    fenced = {"type": "text", "text": "```json\r\n" + json.dumps(trace) + "\r\n```"}
    expected = ("19", (Step("query", "SELECT 1", "sql"),))
    assert answer_and_steps(result(copied, data=trace)) == expected
    assert answer_and_steps(result(fenced, data=trace)) == expected
    assert answer_and_steps(result({"type": "text", "text": "19"}, copied, data=trace)) == expected


@pytest.mark.parametrize(
    "bad",
    [
        None,
        "SELECT 1",
        [None],
        [{"content": "SELECT 1"}],
        [{"kind": "query", "query": []}],
        [{"kind": "query", "content": "  "}],
        [{"kind": "query", "content": "SELECT 1", "language": "python"}],
        [{"kind": "query", "content": "A", "query": "B"}],
        [{"kind": "query", "type": "note", "content": "A"}],
    ],
)
def test_malformed_steps_are_not_subsets(bad):
    # R11 scenario: Missing or incomplete evidence
    data = {"steps": bad, "answer": "19"}
    copy = {"type": "text", "text": json.dumps(data)}
    assert answer_and_steps(result(resource(), copy, data=data)) == ("19", None)


def test_text_and_metadata_are_never_query_sources():
    # R11 scenario: Embedded and structured queries
    prose = "Example\n```sql\nSELECT 42\n```"
    data = {"query": "SELECT 1", "deepLinkUrl": "file:///query-1.sql"}
    text = {"type": "text", "text": prose, "_meta": {"query": "PRIVATE"}}
    csv = resource("file:///sales.csv", "text/csv", "DELETE")
    assert answer_and_steps(result(text, csv, data=data)) == (prose, None)
    assert answer_and_steps(result(text, data={"steps": [{"kind": "note", **data}]})) == (
        prose,
        None,
    )


def test_raw_query_copy_does_not_enter_the_answer():
    # R11 scenario: Embedded and structured queries
    mirror = {"type": "text", "text": "```dax\nEVALUATE PrivateOrders\n```"}
    answer = {"type": "text", "text": "19"}
    assert answer_and_steps(result(answer, mirror, resource()))[0] == "19"


@pytest.mark.parametrize("mirror", ["document", "steps", "record", "query", "fenced"])
def test_mixed_mirror_cannot_enter_r33_answer_or_raw_text(mirror):
    # R11 scenario: Embedded and structured queries
    record = {"kind": "query", "content": "EVALUATE PrivateOrders", "language": "dax"}
    trace = {"steps": [record], "answer": "19", "secret": "PRIVATE"}
    copy = {
        "document": json.dumps(trace, indent=2),
        "steps": json.dumps(trace["steps"]),
        "record": json.dumps(record),
        "query": record["content"],
        "fenced": "```dax\nEVALUATE PrivateOrders\n```",
    }[mirror]
    original, csv = EXPORT["content"]
    text = {"type": "text", "text": "19\n" + copy}
    assert answer_and_steps(result(text, data=trace))[0] == "19"
    text["text"] = copy + original["text"][2:]
    response = result(text, csv, data=trace)
    raw, _ = answer_and_steps(response)
    assert raw == original["text"]
    assert _answer_text(raw, response) == "19"
    response = result({"type": "text", "text": " "}, {"type": "text", "text": copy}, data=trace)
    assert answer_and_steps(response)[0] == "19"


def test_embedded_queries_do_not_forward_metadata_or_private_copies_on_invalid_trace():
    # R11 scenario: Missing or incomplete evidence
    data = EXPORT["structuredContent"]
    mirror = {"type": "text", "text": json.dumps(data)}
    statement = {"type": "text", "text": "EVALUATE PrivateOrders"}
    bad = resource("file:///query-2.sql", media="text/plain", text="PRIVATE")
    response = result(*EXPORT["content"], mirror, bad, statement, resource(), data=data)
    assert answer_and_steps(response) == (EXPORT["content"][0]["text"], None)
    response = result(*EXPORT["content"], mirror, resource(), data=data)
    text, steps = answer_and_steps(response)
    assert len(steps) == 1 and _answer_text(text, response) == "19"
    assert text == EXPORT["content"][0]["text"]


def test_disagreeing_labels_for_a_mirrored_query_disable_checks():
    # R11 scenario: Missing or incomplete evidence
    data = {"steps": [{"kind": "query", "language": "kql", "query": " EVALUATE PrivateOrders"}]}
    assert answer_and_steps(result(resource(), data=data)) == ("", None)
    data["steps"][0]["language"] = "dax"
    assert answer_and_steps(result(resource(), data=data))[1] == (
        Step("query", "EVALUATE PrivateOrders", "dax"),
    )


def test_short_labels_cannot_rewrite_answer_figures():
    # R11 scenario: Embedded and structured queries
    trace = {"steps": [{"kind": "plan", "content": "19"}]}
    response = result({"type": "text", "text": "119 orders"}, resource(text="1"), data=trace)
    assert answer_and_steps(response)[0] == "119 orders"
    csv = resource("file:///orders.csv", "text/csv", "19")
    response = result({"type": "text", "text": "19"}, csv, resource())
    assert answer_and_steps(response)[0] == "19"
