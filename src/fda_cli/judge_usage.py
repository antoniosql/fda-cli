"""Per-assertion accounting, isolated between concurrent answers."""

from __future__ import annotations

from contextvars import ContextVar
from dataclasses import dataclass


class JudgeFailure(Exception):
    """The configured service could not complete a request."""


class InvalidJudgement(Exception):
    """The service responded but its output could not be interpreted."""


@dataclass
class ModelUsage:
    calls: int = 0
    tokens: int | None = 0

    def add(self, calls: int, tokens: int | None) -> None:
        self.calls += calls
        self.tokens = (
            self.tokens + tokens if self.tokens is not None and tokens is not None else None
        )


current_usage: ContextVar[ModelUsage | None] = ContextVar("current_usage", default=None)
