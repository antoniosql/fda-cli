"""Target contract: something that answers a question like a published Data Agent."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol


@dataclass(frozen=True)
class Step:
    """An intermediate step. `kind="query"` carries the generated SQL, KQL or DAX."""

    kind: str
    content: str


@dataclass(frozen=True)
class AgentResponse:
    text: str
    latency_s: float
    steps: tuple[Step, ...] | None = None  # None when the mode cannot see the generated query
    raw: Mapping[str, Any] = field(default_factory=dict)
    raw_text: str | None = None  # Private evidence only when the evaluated text differs.
    task_recoveries: int | None = None  # None for immediate responses. No server IDs.


class TargetError(Exception):
    """Raised by a target. `transient` errors are retried by the target itself."""

    def __init__(
        self, message: str, *, transient: bool = False, fatal: bool = False, hint: str | None = None
    ) -> None:
        super().__init__(message)
        self.hint = hint  # Only static, safe guidance may be shown in the terminal.
        self.transient = transient
        # fatal: no point asking more questions (auth failure, agent not published) -> exit 3
        self.fatal = fatal


class Target(Protocol):
    async def ask(self, question: str, history: Sequence[str] = ()) -> AgentResponse: ...

    async def aclose(self) -> None: ...
