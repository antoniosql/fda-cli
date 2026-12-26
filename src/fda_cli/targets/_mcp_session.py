"""Own one streamable HTTP session and correlate HTTP failures with SDK calls."""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from typing import TYPE_CHECKING, Any

import httpx2 as httpx

from fda_cli.auth import FABRIC_SCOPE
from fda_cli.targets.base import TargetError

if TYPE_CHECKING:
    from mcp import ClientSession
    from mcp.types import CallToolResult


# The SDK turns non-2xx POSTs into generic JSON-RPC errors. Its transport propagates
# the request context, so overlapping calls can retain their own status and Retry-After.
_failures: ContextVar[list[httpx.Response] | None] = ContextVar("mcp_failures", default=None)


async def _observe(response: httpx.Response) -> None:
    failures = _failures.get()
    if failures is not None and response.request.method == "POST" and response.is_error:
        failures.append(response)


@contextmanager
def _http_status() -> Iterator[None]:
    failures: list[httpx.Response] = []
    token = _failures.set(failures)
    try:
        yield
    except Exception:
        if failures:
            failures[0].raise_for_status()
        raise
    finally:
        _failures.reset(token)


@contextmanager
def _private_transport() -> Iterator[None]:
    # A JSON parser exception in this SDK logger can include the entire response.
    # Suppress only our own exchanges, leaving other MCP clients unaffected.
    logger = logging.getLogger("mcp.client.streamable_http")

    def outside_exchange(record: logging.LogRecord) -> bool:
        return _failures.get() is None

    logger.addFilter(outside_exchange)
    try:
        yield
    finally:
        logger.removeFilter(outside_exchange)


class McpSession:
    """Keep the SDK's AnyIO context managers in a single owner task.

    Callers can overlap and are free to finish in any order. Retiring a session
    prevents new calls while allowing existing requests to finish on it.
    """

    def __init__(self, url: str, credential: Any, timeout_s: float) -> None:
        self._ready = asyncio.Event()
        self._stop = asyncio.Event()
        self._error: Exception | None = None
        self._session: ClientSession
        self._close_timeout = min(timeout_s, 5.0)
        self._expires_on = float("inf")
        self.tool: str
        self._argument: str
        self.active = 0
        self._owner = asyncio.create_task(self._serve(url, credential, timeout_s))

    @property
    def usable(self) -> bool:
        return not self._owner.done() and time.time() < self._expires_on

    async def _serve(self, url: str, credential: Any, timeout_s: float) -> None:
        from mcp import ClientSession
        from mcp.client.streamable_http import (  # type: ignore[attr-defined]
            create_mcp_http_client,
            streamable_http_client,
        )

        try:
            try:
                token = await asyncio.to_thread(credential.get_token, FABRIC_SCOPE)
            except Exception:
                raise TargetError(
                    "Fabric authentication failed. Check auth.method and sign in with az login "
                    "for CLI authentication or verify the configured identity.",
                    fatal=True,
                ) from None
            self._expires_on = getattr(token, "expires_on", self._expires_on)
            http = create_mcp_http_client(headers={"Authorization": f"Bearer {token.token}"})
            http.event_hooks["response"].append(_observe)
            with _private_transport():
                async with (
                    http,
                    streamable_http_client(url, http_client=http) as (read, write),
                    ClientSession(read, write, read_timeout_seconds=timeout_s) as session,
                ):
                    with _http_status():
                        await session.initialize()
                        tools = (await session.list_tools()).tools
                    if not tools:
                        raise TargetError(
                            "Fabric MCP exposes no tools. Check the published agent.", fatal=True
                        )
                    self._session = session
                    self.tool = tools[0].name
                    props = (tools[0].input_schema or {}).get("properties") or {}
                    self._argument = next(iter(props), "question")
                    self._ready.set()
                    await self._stop.wait()
        except Exception as exc:
            self._error = exc
        finally:
            self._ready.set()

    async def call(self, question: str) -> CallToolResult:
        from mcp.types import CallToolResult

        await self._ready.wait()
        if self._error:
            raise self._error
        with _http_status():
            result = await self._session.call_tool(self.tool, {self._argument: question})
        if not isinstance(result, CallToolResult):
            raise TargetError("Unexpected MCP tool result. Check the agent's MCP version.")
        return result

    async def close(self) -> None:
        self._stop.set()
        try:
            if self._ready.is_set():
                # A stalled best-effort DELETE must not hold up the run or a retry.
                await asyncio.wait([self._owner], timeout=self._close_timeout)
        finally:
            if not self._owner.done():
                self._owner.cancel()
            await asyncio.gather(self._owner, return_exceptions=True)
