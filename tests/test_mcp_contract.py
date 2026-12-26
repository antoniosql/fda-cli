"""Exercise the real MCP client on loopback, including the HTTP error boundary."""

import asyncio
import json
import threading
import time
from contextlib import aclosing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from fda_cli.auth import FABRIC_SCOPE
from fda_cli.targets import TargetError, _mcp_session
from fda_cli.targets.mcp_remote import McpRemoteTarget

SESSION = "local-session"


class Credential:
    issued = 0

    def get_token(self, scope):
        assert scope == FABRIC_SCOPE
        self.issued += 1
        return SimpleNamespace(token=f"dummy-{self.issued}", expires_on=time.time() + 3600)


@pytest.fixture
def endpoint(monkeypatch):
    """A streamable HTTP server with a script of one-shot faults at a chosen method."""
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    monkeypatch.setenv("no_proxy", "127.0.0.1")
    state = SimpleNamespace(
        credential=Credential(),
        methods=[],
        calls=[],
        closed=[],
        fail_at="tools/call",
        faults=[],
        retry_after=0,
        stall_body=False,
        stall_delete=False,
        started=threading.Event(),
        release=threading.Event(),
    )

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def reply(self, status, payload=b"", session=None):
            content = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(content)))
            if session:
                self.send_header("Mcp-Session-Id", session)
            if status == 429:
                self.send_header("Retry-After", str(state.retry_after))
            self.end_headers()
            if status == 429 and state.stall_body:
                state.release.wait(5)
                return
            self.wfile.write(content)

        def do_GET(self):
            self.reply(405)  # No server-initiated stream.

        def do_DELETE(self):
            state.closed.append(self.headers.get("Mcp-Session-Id"))
            if state.stall_delete:
                state.release.wait(5)
                return
            self.reply(204)

        def do_POST(self):
            message = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            method = message["method"]
            state.methods.append(method)
            if method.startswith("notifications/"):
                return self.reply(202)
            if self.headers.get("Authorization") != f"Bearer dummy-{state.credential.issued}":
                return self.reply(403)
            if method != "initialize" and self.headers.get("Mcp-Session-Id") != SESSION:
                return self.reply(400)
            if method == "tools/call":
                state.calls.append(message["params"]["arguments"])
            fault = state.faults.pop(0) if state.fail_at == method and state.faults else None
            if isinstance(fault, int):
                return self.reply(fault, {"message": "PRIVATE"})
            if fault == "disconnect":
                return  # End the TCP connection without sending a status line.
            if fault == "timeout":
                state.release.wait(5)
                return
            if fault == "invalid-json":
                return self.reply(200, b"PRIVATE")
            session = None
            if method == "initialize":
                session = SESSION
                result = {
                    "protocolVersion": message["params"]["protocolVersion"],
                    "capabilities": {"tools": {}},
                    "serverInfo": {"name": "loopback", "version": "1"},
                }
            elif method == "tools/list":
                schema = {"type": "object", "properties": {"prompt": {"type": "string"}}}
                result = {"tools": [{"name": "ask", "inputSchema": schema}]}
            elif fault == "malformed":
                result = {"content": "PRIVATE"}
            else:
                question = message["params"]["arguments"]["prompt"]
                if question == "slow":
                    state.started.set()
                    state.release.wait(5)
                result = {"content": [{"type": "text", "text": question.upper()}]}
            self.reply(200, {"jsonrpc": "2.0", "id": message["id"], "result": result}, session)

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        state.url = f"http://127.0.0.1:{server.server_port}/agent"
        thread = threading.Thread(target=server.serve_forever, args=(0.02,))
        thread.start()
        try:
            yield state
        finally:
            state.release.set()
            server.shutdown()
            thread.join()


async def test_shared_session_keeps_replies_independent(endpoint):
    # R35 scenario: Concurrent independent questions
    async with aclosing(McpRemoteTarget(endpoint.url, endpoint.credential, retries=0)) as target:
        first = asyncio.create_task(target.ask("slow"))
        try:
            assert await asyncio.to_thread(endpoint.started.wait, 3)
            second = await asyncio.wait_for(target.ask("fast"), 3)
            assert not first.done() and second.text == "FAST"
        finally:
            endpoint.release.set()
            answer = await first
        assert answer.text == "SLOW"
        assert (await target.ask("fast")).text == "FAST"
        assert not endpoint.closed
    assert endpoint.methods.count("initialize") == endpoint.methods.count("tools/list") == 1
    assert endpoint.calls == [{"prompt": name} for name in ("slow", "fast", "fast")]
    assert endpoint.closed == [SESSION]


@pytest.mark.parametrize("method", ["initialize", "tools/call"])
async def test_renew_after_401_without_transient_retries(endpoint, method):
    # R35 scenario: Renew a rejected credential
    # R4 scenario: Expired token
    endpoint.fail_at = method
    endpoint.faults = [401]
    async with aclosing(McpRemoteTarget(endpoint.url, endpoint.credential, retries=0)) as target:
        assert (await target.ask("count")).text == "COUNT"
    assert endpoint.credential.issued == 2
    assert endpoint.methods.count("initialize") == 2
    assert endpoint.methods.count(method) == 2


async def test_expired_session_is_replaced_before_next_request(endpoint, monkeypatch):
    # R35 scenario: Renew a rejected credential
    # R4 scenario: Expired token
    async with aclosing(McpRemoteTarget(endpoint.url, endpoint.credential)) as target:
        assert (await target.ask("first")).text == "FIRST"
        clock = SimpleNamespace(time=lambda: time.time() + 7200)
        monkeypatch.setattr(_mcp_session, "time", clock)
        assert (await target.ask("next")).text == "NEXT"
    assert endpoint.credential.issued == 2
    assert endpoint.calls == [{"prompt": "first"}, {"prompt": "next"}]
    assert endpoint.closed == [SESSION, SESSION]


async def test_renewal_drains_previous_calls(endpoint):
    # R35 scenario: Renew a rejected credential
    async with aclosing(McpRemoteTarget(endpoint.url, endpoint.credential, retries=0)) as target:
        first = asyncio.create_task(target.ask("slow"))
        try:
            assert await asyncio.to_thread(endpoint.started.wait, 3)
            endpoint.faults = [401]
            assert (await asyncio.wait_for(target.ask("fast"), 3)).text == "FAST"
            assert not endpoint.closed and not first.done()
        finally:
            endpoint.release.set()
            answer = await first
        assert answer.text == "SLOW"
    assert endpoint.credential.issued == 2
    assert endpoint.calls == [{"prompt": name} for name in ("slow", "fast", "fast")]
    assert endpoint.closed == [SESSION, SESSION]


@pytest.mark.parametrize("status", [401, 403, 404])
async def test_fatal_status_stops_without_retrying_indefinitely(endpoint, status):
    # R35 scenario: Renew a rejected credential
    # R4 scenario: Unpublished agent
    endpoint.fail_at = "initialize"
    endpoint.faults = [status] * 4
    async with aclosing(McpRemoteTarget(endpoint.url, endpoint.credential, retries=2)) as target:
        with pytest.raises(TargetError) as error:
            await target.ask("count")
    assert error.value.fatal
    assert endpoint.methods.count("initialize") == (2 if status == 401 else 1)
    if status == 404:
        assert "publish" in str(error.value).lower()
    diagnostic = f"{error.value} {error.value.hint}"
    assert "dummy-" not in diagnostic and "PRIVATE" not in diagnostic


@pytest.mark.parametrize(
    ("fault", "delay"), [(429, 0), (429, 7), (503, None), ("disconnect", None)]
)
async def test_transient_retry(endpoint, fault, delay, monkeypatch):
    # R35 scenario: Temporary transport failures
    # R6 scenario: Throttling
    # Intercept adapter backoff only, leaving the SDK and event loop untouched.
    sleep = AsyncMock()
    clock = SimpleNamespace(**vars(asyncio))
    clock.sleep = sleep
    monkeypatch.setattr("fda_cli.targets.mcp_remote.asyncio", clock)
    endpoint.retry_after = delay
    endpoint.faults = [fault]
    async with aclosing(McpRemoteTarget(endpoint.url, endpoint.credential, retries=1)) as target:
        assert (await target.ask("count")).text == "COUNT"
    assert endpoint.calls == [{"prompt": "count"}] * 2
    sleep.assert_awaited_once()
    if delay is not None:
        sleep.assert_awaited_once_with(delay)
        assert endpoint.methods.count("initialize") == 1
    else:
        assert endpoint.methods.count("initialize") == 2


@pytest.mark.parametrize("fault", ["timeout", "malformed", "invalid-json", 429])
async def test_transport_error_is_bounded_and_private(endpoint, fault, caplog, capsys):
    # R35 scenario: Temporary transport failures
    endpoint.faults = [fault]
    target = McpRemoteTarget(endpoint.url, endpoint.credential, timeout_s=0.5, retries=0)
    async with aclosing(target):
        with pytest.raises(TargetError) as error:
            await asyncio.wait_for(target.ask("count"), 3)
    assert endpoint.calls == [{"prompt": "count"}]
    output = capsys.readouterr()
    diagnostic = f"{error.value} {error.value.hint} {caplog.text} {output.out} {output.err}"
    assert "PRIVATE" not in diagnostic and "dummy-" not in diagnostic


async def test_cancel_after_throttle_headers_does_not_retry(endpoint, monkeypatch):
    # R34 scenario: Clean termination
    # R35 scenario: Temporary transport failures
    endpoint.faults = [429]
    endpoint.stall_body = True
    received = asyncio.Event()
    observe = _mcp_session._observe

    async def on_headers(response):
        await observe(response)
        if response.status_code == 429:
            received.set()

    monkeypatch.setattr(_mcp_session, "_observe", on_headers)
    async with aclosing(McpRemoteTarget(endpoint.url, endpoint.credential, retries=1)) as target:
        task = asyncio.create_task(target.ask("count"))
        try:
            await asyncio.wait_for(received.wait(), 3)
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        assert task.cancelled()
    assert endpoint.calls == [{"prompt": "count"}]


async def test_close_cannot_hang_on_delete(endpoint):
    # R34 scenario: Clean termination
    # R35 scenario: Temporary transport failures
    endpoint.stall_delete = True
    target = McpRemoteTarget(endpoint.url, endpoint.credential, timeout_s=0.5, retries=0)
    try:
        await target.ask("count")
    finally:
        await asyncio.wait_for(target.aclose(), 2.5)
    assert endpoint.closed == [SESSION]
