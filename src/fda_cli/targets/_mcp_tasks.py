"""MCP 2025-11-25 task negotiation and attempt-local continuation (R47)."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from typing import TYPE_CHECKING, Any

from fda_cli.targets.base import TargetError

if TYPE_CHECKING:
    from mcp import ClientSession, types
    from mcp.shared.dispatcher import Dispatcher


VERSION = "2025-11-25"
_RELATED = "io.modelcontextprotocol/related-task"


def _failure(hint: str) -> TargetError:
    return TargetError(hint, hint=hint)


def _check_related(raw: dict[str, Any], task_id: str | None) -> None:
    meta = raw.get("_meta", {})
    if not isinstance(meta, dict):
        raise _failure("Invalid MCP task metadata. The question was not repeated.")
    if _RELATED in meta:
        related = meta[_RELATED]
        if not task_id or not isinstance(related, dict) or related.get("taskId") != task_id:
            raise _failure("Mismatched MCP task result. The question was not repeated.")


class ExpiredSession(Exception):
    """Request credential renewal without resubmitting a pending task."""


async def initialize(session: ClientSession) -> None:
    """Advertise task support using the SDK's public handshake and adoption API."""
    from mcp import types
    from mcp_types.version import HANDSHAKE_PROTOCOL_VERSIONS

    from fda_cli import __version__

    request = types.InitializeRequest(
        params=types.InitializeRequestParams(
            protocol_version=VERSION,
            capabilities=types.ClientCapabilities(tasks=types.ClientTasksCapability()),
            client_info=types.Implementation(name="fda-cli", version=__version__),
        )
    )
    result = await session.send_request(request, types.InitializeResult)
    if result.protocol_version not in HANDSHAKE_PROTOCOL_VERSIONS:
        raise _failure("Unsupported MCP protocol version. Check the endpoint.")
    session.adopt(result)
    await session.send_notification(types.InitializedNotification())


def task_support(session: ClientSession, tool: types.Tool) -> bool:
    capabilities = session.server_capabilities
    tasks = capabilities.tasks if capabilities else None
    tools = tasks.requests.tools if tasks and tasks.requests else None
    support = tool.execution.task_support if tool.execution else None
    available = session.protocol_version == VERSION and tools is not None and tools.call is not None
    if support == "required" and not available:
        raise _failure("The MCP tool requires tasks without compatible server support.")
    return available and support in ("required", "optional")


@dataclass
class TaskProgress:
    """One per question. Never copy a handle or server status into results."""

    started: float | None = None
    task_id: str | None = field(default=None, repr=False)
    tool: str | None = None
    completed: bool = False
    poll_at: float = 0
    recoveries: int = 0

    def _accept(self, task: types.Task) -> None:
        # The SDK models timestamps as strings. Only the server can determine
        # whether a task has actually been purged after its retention interval.
        created = datetime.fromisoformat(task.created_at)
        updated = datetime.fromisoformat(task.last_updated_at)
        if (
            not created.tzinfo
            or not updated.tzinfo
            or updated < created
            or not task.task_id.strip()
            or not task.task_id.isprintable()
            or (self.task_id is not None and task.task_id != self.task_id)
            or (task.ttl is not None and task.ttl < 0)
            or (task.poll_interval is not None and task.poll_interval < 0)
        ):
            raise _failure("Invalid or mismatched MCP task. The question was not repeated.")
        if task.status not in ("working", "completed"):
            if task.status == "input_required":
                raise _failure("The MCP task requires interactive input. Check the question.")
            if task.status == "cancelled":
                raise _failure("The MCP task was cancelled. Check the service.")
            raise _failure("The MCP task failed. Check the service and permissions.")
        self.task_id = task.task_id
        self.completed = task.status == "completed"
        interval = task.poll_interval if task.poll_interval is not None else 1000
        self.poll_at = asyncio.get_running_loop().time() + max(interval, 10) / 1000

    async def execute(
        self,
        session: ClientSession,
        dispatcher: Dispatcher[Any],
        tool: str,
        arguments: dict[str, str],
        started: float,
        usable: Callable[[], bool],
    ) -> types.CallToolResult:
        from mcp import types
        from mcp.shared.inbound import (
            MCP_NAME_HEADER,
            MCP_PROTOCOL_VERSION_HEADER,
            encode_header_value,
        )

        # ClientSession.send_request validates tools/call against CallToolResult
        # before deserialisation in SDK 2.3. Use the same session's dispatcher
        # for the extra response shape, then validate each branch explicitly.
        headers = {MCP_PROTOCOL_VERSION_HEADER: VERSION}
        if self.tool is None:
            self.started = started
            self.tool = tool
            raw = await dispatcher.send_raw_request(
                "tools/call",
                {"name": tool, "arguments": arguments, "task": {}},
                {"headers": {**headers, MCP_NAME_HEADER: encode_header_value(tool)}},
            )
            if "task" not in raw:
                return await _result(session, tool, raw)
            if "content" in raw:
                raise _failure("Ambiguous MCP task response. The question was not repeated.")
            self._accept(types.Task.model_validate(raw["task"], strict=True, by_name=False))
            _check_related(raw, self.task_id)
        elif self.tool != tool or not self.task_id:
            raise _failure("Cannot resume the MCP task on this tool.")

        while not self.completed:
            await asyncio.sleep(max(0, self.poll_at - asyncio.get_running_loop().time()))
            if not usable():
                raise ExpiredSession
            status = await dispatcher.send_raw_request(
                "tasks/get", {"taskId": self.task_id}, {"headers": headers}
            )
            _check_related(status, self.task_id)
            self._accept(types.Task.model_validate(status, strict=True, by_name=False))
        if not usable():
            raise ExpiredSession
        payload = await dispatcher.send_raw_request(
            "tasks/result", {"taskId": self.task_id}, {"headers": headers}
        )
        return await _result(session, tool, payload, self.task_id)


async def _result(
    session: ClientSession, tool: str, raw: dict[str, Any], task_id: str | None = None
) -> types.CallToolResult:
    from mcp import types

    _check_related(raw, task_id)
    if "task" in raw or ("taskId" in raw and raw["taskId"] != task_id):
        raise _failure("Invalid MCP task result. The question was not repeated.")
    if raw.get("resultType", "complete") != "complete" or "inputRequests" in raw:
        raise _failure("The MCP tool did not return a final response. Check the question.")
    result = types.CallToolResult.model_validate(raw, by_name=False)
    if not result.is_error:
        await session.validate_tool_result(tool, result)
    return result
