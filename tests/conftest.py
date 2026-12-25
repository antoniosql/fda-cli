from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import httpx2 as httpx
import pytest

from fda_cli.suite.models import AssertionSpec, ResolvedCase


@pytest.fixture
def mock_judge_http(monkeypatch):
    def install(handler):
        transport = httpx.MockTransport(handler)
        monkeypatch.setattr(
            httpx.AsyncHTTPTransport, "handle_async_request", transport.handle_async_request
        )

    return install


@pytest.fixture
def quickstart_dir() -> Path:
    return Path(__file__).resolve().parents[1] / "examples" / "quickstart"


@pytest.fixture
def make_case() -> Callable[..., ResolvedCase]:
    def _make(
        expect: list[dict[str, object]],
        *,
        id: str = "case-1",
        question: str = "What was the total revenue in 2025?",
        severity: str = "major",
        repeat: int = 1,
        policy: str = "majority",
    ) -> ResolvedCase:
        return ResolvedCase(
            id=id,
            agent="sales",
            question=question,
            expect=tuple(AssertionSpec.model_validate(e) for e in expect),
            severity=severity,  # type: ignore[arg-type]
            tags=(),
            repeat=repeat,
            policy=policy,  # type: ignore[arg-type]
            source=None,
            reference_query=None,
            turns=(),
            suite_file="tests/agents/sales/core.yaml",
        )

    return _make


@pytest.fixture
def write(tmp_path: Path) -> Callable[[str, str], Path]:
    def _write(name: str, content: str) -> Path:
        p = tmp_path / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")
        return p

    return _write
