"""Transport error mapping and an offline replay through the MCP SDK."""

import json
from email.utils import formatdate
from pathlib import Path
from types import SimpleNamespace

import httpx2 as httpx
import pytest
from mcp import types

from fda_cli.cli import main
from fda_cli.reporters import markdown
from fda_cli.results import RunResult
from fda_cli.targets.mcp_remote import _answer_text, _is_transport_error, _retry_after, _status_of

EXPORT = json.loads((Path(__file__).parent / "fixtures/fabric_csv.json").read_text("utf-8"))
NOTICE = EXPORT["content"][0]["text"].split("\n\n")[1]


class FakeHTTPStatusError(Exception):
    def __init__(self, status: int, headers: dict[str, str] | None = None) -> None:
        super().__init__(f"HTTP {status}")
        self.response = SimpleNamespace(status_code=status, headers=headers or {})


class TransportError(Exception):  # matched by class name, like httpx/httpx2
    pass


class ConnectError(TransportError):
    pass


def test_status_found_inside_exception_group() -> None:
    group = ExceptionGroup("tg", [ValueError("x"), FakeHTTPStatusError(429, {"Retry-After": "7"})])
    assert _status_of(group) == 429
    assert _retry_after(group) == 7.0


def test_retry_after_http_date(monkeypatch: pytest.MonkeyPatch) -> None:
    # R35 scenario: Temporary transport failures
    now = 1_800_000_000
    monkeypatch.setattr("fda_cli.targets.mcp_remote.time", SimpleNamespace(time=lambda: now))
    for offset, delay in [(7, 7), (-1, 0)]:
        header = formatdate(now + offset, usegmt=True)
        assert _retry_after(FakeHTTPStatusError(429, {"Retry-After": header})) == delay
    assert _retry_after(FakeHTTPStatusError(429, {"Retry-After": "invalid"})) is None


def test_transport_error_detected_by_name() -> None:
    assert _is_transport_error(ConnectError("boom"))
    assert not _is_transport_error(ValueError("boom"))


@pytest.mark.parametrize(
    "text",
    [
        NOTICE,
        "\n\n" + NOTICE,
        "19 " + NOTICE,
        "19\n\n" + NOTICE + "\nThe reported total is under review.",
        "19\n\n" + NOTICE.replace("orders_2025_01.csv", "different.csv"),
        "19\n\n" + NOTICE.replace("orders_2025_01.csv", "orders_2025_01.csv, missing.csv"),
    ],
)
def test_unverified_notice_is_answer_text(text):
    # R33 scenario: Unverified or ambiguous notice
    result = types.CallToolResult.model_validate(EXPORT)
    assert _answer_text(text, result) == text


def test_csv_requires_evidence():
    # R33 scenario: Unverified or ambiguous notice
    result = types.CallToolResult.model_validate(EXPORT)
    text = EXPORT["content"][0]["text"]
    resource = result.content.pop()
    assert _answer_text(text, result) == text
    result.content.append(resource)
    resource.resource.mime_type = "text/plain"
    assert _answer_text(text, result) == text


def test_multiple_exports_and_encoded_filenames():
    # R33 scenario: Matching CSV attachment
    result = types.CallToolResult.model_validate(EXPORT)
    result.content.append(
        types.EmbeddedResource(
            type="resource",
            resource=types.TextResourceContents(
                uri="file:///order%20detail.csv", mime_type="text/csv; charset=utf-8", text=""
            ),
        )
    )
    text = "50%\r\n\r\n" + NOTICE.replace(".csv", ".csv, order detail.csv") + "\r\n"
    assert _answer_text(text, result) == "50%"


def test_fabric_csv_through_sdk_and_cli(write, tmp_path, monkeypatch, mock_judge_http, capsys):
    # R33 scenario: Matching CSV attachment
    # R33 scenario: Private evidence round trip
    cfg = write(
        "fda-cli.yaml",
        """version: 1
agents:
  sales:
    suites: tests
    environments:
      lab: {workspace_id: workspace, data_agent_id: demo, mcp_url: https://mcp.invalid/test}
judge: {endpoint: https://judge.invalid/v1/responses, model: test}
""",
    )
    write(
        "tests/orders.yaml",
        r"""version: 1
agent: sales
cases:
  - id: count
    question: Count orders.
    expect:
      - numeric: {value: 19, pick: first}
      - regex: '^\d+$'
      - llm_judge: {expected_answer: Nineteen orders}
""",
    )
    calls = []

    def respond(request):
        body = json.loads(request.content)
        if request.url.host == "judge.invalid":
            calls.append("judge")
            assert "authorization" not in request.headers
            assert "Actual answer: 19\n" in body["input"][0]["content"]
            assert "csv" not in str(body) and "private_" not in str(body)
            msg = {
                "type": "message",
                "role": "assistant",
                "content": [{"type": "output_text", "text": "yes"}],
            }
            return httpx.Response(200, json={"status": "completed", "output": [msg]})
        assert request.url.host == "mcp.invalid"
        method = body["method"]
        calls.append(method)
        if method == "initialize":
            result = {
                "protocolVersion": body["params"]["protocolVersion"],
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "test", "version": "1"},
            }
        elif method == "notifications/initialized":
            return httpx.Response(202)
        elif method == "tools/list":
            schema = {"type": "object", "properties": {"prompt": {"type": "string"}}}
            result = {"tools": [{"name": "ask", "inputSchema": schema}]}
        else:
            assert method == "tools/call"
            assert body["params"]["arguments"] == {"prompt": "Count orders."}
            result = EXPORT
        return httpx.Response(200, json={"jsonrpc": "2.0", "id": body["id"], "result": result})

    credential = SimpleNamespace(get_token=lambda scope: SimpleNamespace(token="test-token"))
    monkeypatch.setattr("fda_cli.auth.make_credential", lambda method: credential)
    mock_judge_http(respond)
    out = tmp_path / "out"
    args = ["run", "--config", str(cfg), "--agent", "sales", "--env", "lab", "--out", str(out)]
    assert main(args) == 0
    assert calls == ["initialize", "notifications/initialized", "tools/list", "tools/call", "judge"]
    saved = RunResult.read(out / "results.json")
    attempt = saved.cases[0].attempts[0]
    assert attempt.status == "pass" and attempt.answer == "19"
    assert attempt.raw_answer == EXPORT["content"][0]["text"]
    line = json.loads((out / "results.jsonl").read_text("utf-8"))
    assert line["attempts"][0]["raw_answer"] == attempt.raw_answer
    old = saved.to_dict()
    del old["cases"][0]["attempts"][0]["raw_answer"]
    assert RunResult.from_dict(old).cases[0].attempts[0].raw_answer is None
    captured = capsys.readouterr()
    reports = captured.out + captured.err + markdown.render(saved, saved.gate, details=True)
    reports += (out / "junit.xml").read_text("utf-8") + (out / "report.md").read_text("utf-8")
    assert "orders_2025_01.csv" not in reports
    for path in out.iterdir():
        evidence = path.read_text("utf-8")
        assert "test-token" not in evidence and "private_" not in evidence
