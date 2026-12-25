"""Remote mode: ask the published Data Agent through its MCP endpoint (R4, R6).

Facts from Microsoft's docs (Dec 2026, preview):
- URL: https://api.fabric.microsoft.com/v1/mcp/workspaces/{ws}/dataagents/{id}/agent
- Works only when the agent is published; the server exposes a single tool.
- Bearer token for https://api.fabric.microsoft.com/.default (user or service principal).
- Clients run initialize -> tools/list -> tools/call over streamable HTTP.

Written against the MCP Python SDK 2.x (`streamable_http_client` + `create_mcp_http_client`).

TODO(spike): confirm whether the tool returns the generated query (steps), whether calls can
share a thread (R7), handle long-running task ids, and reuse one MCP session per run instead of
one per question.
"""

from __future__ import annotations

import asyncio
import random
import re
import time
from collections.abc import Sequence
from typing import TYPE_CHECKING, Any
from urllib.parse import unquote, urlsplit

from fda_cli.auth import FABRIC_SCOPE
from fda_cli.targets.base import AgentResponse, TargetError

if TYPE_CHECKING:
    from mcp.types import CallToolResult

TRANSIENT_STATUS = {408, 429, 500, 502, 503, 504}
_EXPORT_NOTICE = re.compile(
    r"(?:\r?\n){2}File\(s\) ([^\r\n]+) were generated as a result of the query\.\s*\Z"
)


def _answer_text(text: str, result: CallToolResult) -> str:
    """Remove only Fabric's final export paragraph backed by embedded CSV files."""
    from mcp.types import EmbeddedResource

    notice = _EXPORT_NOTICE.search(text)
    if not notice or not text[: notice.start()].strip():
        return text

    attached = set()
    for block in result.content:
        if not isinstance(block, EmbeddedResource):
            continue
        resource = block.resource
        if (resource.mime_type or "").partition(";")[0].strip().lower() != "text/csv":
            continue
        try:
            uri = urlsplit(str(resource.uri))
            name = unquote(uri.path.rsplit("/", 1)[-1], errors="strict")
        except ValueError:
            continue
        if uri.scheme == "file" and name.lower().endswith(".csv"):
            attached.add(name)
    names = notice.group(1).split(", ")
    if not all(name in attached for name in names):
        return text
    return text[: notice.start()]


def _walk(exc: BaseException) -> list[BaseException]:
    """The exception and everything nested in exception groups or causes."""
    out = [exc]
    for inner in getattr(exc, "exceptions", ()):
        out.extend(_walk(inner))
    if exc.__cause__ is not None:
        out.extend(_walk(exc.__cause__))
    return out


def _status_of(exc: BaseException) -> int | None:
    for e in _walk(exc):
        status = getattr(getattr(e, "response", None), "status_code", None)
        if isinstance(status, int):
            return status
    return None


def _retry_after(exc: BaseException) -> float | None:
    for e in _walk(exc):
        headers = getattr(getattr(e, "response", None), "headers", None)
        value = headers.get("Retry-After") if headers is not None else None
        if value and str(value).isdigit():
            return float(value)
    return None


def _is_transport_error(exc: BaseException) -> bool:
    # httpx / httpx2 transport errors, matched by name to avoid importing either library.
    return any(
        cls.__name__ in {"TransportError", "TimeoutException"}
        for e in _walk(exc)
        for cls in type(e).__mro__
    )


class McpRemoteTarget:
    def __init__(
        self,
        url: str,
        credential: Any,
        *,
        timeout_s: float = 120,
        retries: int = 3,
    ) -> None:
        self.url = url
        self._credential = credential
        self._timeout_s = timeout_s
        self._retries = retries

    async def _headers(self) -> dict[str, str]:
        token = await asyncio.to_thread(self._credential.get_token, FABRIC_SCOPE)
        return {"Authorization": f"Bearer {token.token}"}

    async def _call_once(self, question: str) -> AgentResponse:
        from mcp import ClientSession, types
        from mcp.client.streamable_http import (  # type: ignore[attr-defined]
            create_mcp_http_client,
            streamable_http_client,
        )

        http_client = create_mcp_http_client(headers=await self._headers())
        started = time.perf_counter()
        async with (
            http_client,
            streamable_http_client(self.url, http_client=http_client) as (read, write),
            ClientSession(read, write, read_timeout_seconds=self._timeout_s) as session,
        ):
            await session.initialize()
            tools = (await session.list_tools()).tools
            if not tools:
                raise TargetError("the MCP endpoint exposes no tools", fatal=True)
            tool = tools[0]
            props = (tool.input_schema or {}).get("properties") or {}
            arg_name = next(iter(props), "question")  # docs: first input property
            result = await session.call_tool(tool.name, {arg_name: question})
        latency = time.perf_counter() - started
        if not isinstance(result, types.CallToolResult):
            raise TargetError(f"unexpected MCP result type: {type(result).__name__}")
        text = "\n".join(b.text for b in result.content if isinstance(b, types.TextContent))
        if result.is_error:
            raise TargetError(f"agent returned an error: {text[:300]}")
        answer = _answer_text(text, result)
        return AgentResponse(
            text=answer,
            raw_text=text if answer != text else None,
            latency_s=latency,
            steps=None,  # TODO(spike): map steps if the tool returns the generated query
            raw={"tool": tool.name},
        )

    async def ask(self, question: str, history: Sequence[str] = ()) -> AgentResponse:
        if history:
            raise TargetError("multi-turn cases need R7 (v0.2, pending spike)")
        attempt = 0
        while True:
            try:
                return await asyncio.wait_for(self._call_once(question), self._timeout_s + 10)
            except TargetError:
                raise
            except Exception as exc:
                error: BaseException = exc
                status = _status_of(exc)
                if status in (401, 403):
                    raise TargetError(
                        f"authentication or permission error ({status}) calling {self.url}",
                        fatal=True,
                    ) from exc
                if status == 404:
                    raise TargetError(
                        "agent not found or not published: publish it before testing (R4)",
                        fatal=True,
                    ) from exc
                transient = (
                    isinstance(exc, TimeoutError)
                    or status in TRANSIENT_STATUS
                    or _is_transport_error(exc)
                )
            if not transient or attempt >= self._retries:
                raise TargetError(f"{type(error).__name__}: {error}", transient=transient)
            delay = _retry_after(error) or min(2**attempt + random.random(), 30)
            attempt += 1
            await asyncio.sleep(delay)

    async def aclose(self) -> None:
        return None
