"""Unit tests for error mapping. Contract tests against a real MCP server come with the spike."""

from types import SimpleNamespace

from fda_cli.targets.mcp_remote import _is_transport_error, _retry_after, _status_of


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


def test_transport_error_detected_by_name() -> None:
    assert _is_transport_error(ConnectError("boom"))
    assert not _is_transport_error(ValueError("boom"))
