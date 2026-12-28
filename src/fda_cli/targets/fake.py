"""Scripted target for tests and demos. No network."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from itertools import cycle
from typing import Any

from fda_cli.targets.base import AgentResponse, ConversationTarget, Exchange, Step, TargetError

Answer = str | list[str] | Callable[[str], str] | TargetError


class FakeTarget(ConversationTarget):
    def __init__(
        self,
        answers: Mapping[str, Answer],
        *,
        latency_s: float = 0.1,
        queries: Mapping[str, str] | None = None,
    ) -> None:
        self._answers = dict(answers)
        self._cycles: dict[str, Any] = {}
        self._latency = latency_s
        self._queries = dict(queries or {})
        self.calls: list[str] = []
        self.histories: list[tuple[Exchange, ...]] = []

    async def _ask_turn(self, question: str, previous: Sequence[Exchange]) -> AgentResponse:
        self.calls.append(question)
        self.histories.append(tuple(previous))
        answer = self._answers.get(question, "I do not have information about that.")
        if isinstance(answer, TargetError):
            raise answer
        if isinstance(answer, list):
            it = self._cycles.setdefault(question, cycle(answer))
            text = next(it)
        elif callable(answer):
            text = answer(question)
        else:
            text = answer
        steps = None
        if question in self._queries:
            steps = (Step(kind="query", content=self._queries[question]),)
        return AgentResponse(text=text, latency_s=self._latency, steps=steps)

    async def aclose(self) -> None:
        return None
