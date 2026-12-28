"""Target contract: something that answers a question like a published Data Agent."""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol


@dataclass(frozen=True)
class Step:
    """An intermediate step. `kind="query"` carries the generated SQL, KQL or DAX."""

    kind: str
    content: str = field(repr=False)
    language: str | None = None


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
        self,
        message: str,
        *,
        transient: bool = False,
        fatal: bool = False,
        hint: str | None = None,
        task_recoveries: int | None = None,
    ) -> None:
        super().__init__(message)
        self.hint = hint  # Only static, safe guidance may be shown in the terminal.
        self.transient = transient
        # fatal: no point asking more questions (auth failure, agent not published) -> exit 3
        self.fatal = fatal
        # A completed server task can still yield an unusable conversational reply.
        self.task_recoveries = task_recoveries


class Target(Protocol):
    async def ask(
        self,
        question: str,
        history: Sequence[str] = (),
        *,
        on_prior_answer: Callable[[AgentResponse], None] | None = None,
    ) -> AgentResponse: ...

    async def aclose(self) -> None: ...


@dataclass(frozen=True)
class Exchange:
    question: str
    answer: str


class ConversationTarget(ABC):
    """Keep earlier exchanges local to one attempt, independent of transport state."""

    @abstractmethod
    async def _ask_turn(self, question: str, previous: Sequence[Exchange]) -> AgentResponse: ...

    async def ask(
        self,
        question: str,
        history: Sequence[str] = (),
        *,
        on_prior_answer: Callable[[AgentResponse], None] | None = None,
    ) -> AgentResponse:
        previous: list[Exchange] = []
        for prior in history:
            response = await self._ask_turn(prior, previous)
            if not response.text.strip():
                hint = "An earlier turn returned no text. Check the conversation and data source."
                raise TargetError(hint, hint=hint, task_recoveries=response.task_recoveries)
            previous.append(Exchange(prior, response.text))
            if on_prior_answer:
                on_prior_answer(response)
        return await self._ask_turn(question, previous)
