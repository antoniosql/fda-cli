import pytest

from fda_cli.cli import main


def test_offline_compatibility_warnings(write, capsys, monkeypatch):
    # R36 scenario: Offline compatibility warnings
    # R7 scenario: Conversation authoring
    # R11 scenario: Query assertion authoring
    def offline(*args, **kwargs):
        pytest.fail("validation must stay offline")

    monkeypatch.setattr("fda_cli.auth.make_credential", offline)
    monkeypatch.setattr("fda_cli.targets.mcp_remote.McpRemoteTarget", offline)
    monkeypatch.setattr("fda_cli.cli._evaluation_context", offline)
    cfg = write(
        "fda-cli.yaml",
        "version: 1\nagents:\n  sales:\n    suites: tests\n    environments: {}\n",
    )
    suite = write(
        "tests/orders.yaml",
        """version: 1
agent: sales
cases:
  - id: count
    question: Count all orders.
    expect: [{numeric: 12}]
  - id: trace
    question: List orders.
    expect:
      - query_contains: PRIVATE
      - query_not_contains: DELETE
      - query_contains: SELECT
  - id: follow-up
    turns: [PRIVATE]
    repeat: 3
    question: What about last year?
    expect: [{llm_judge: {expected_answer: PRIVATE}}]
""",
    )
    assert main(["validate", "--config", str(cfg)]) == 0
    output = capsys.readouterr()
    assert "OK: 3 cases" in output.out
    trace, turns = output.err.splitlines()
    for warning in (trace, turns):
        assert "warning" in warning and str(suite) in warning
    assert "trace" in trace and "query_not_contains" in trace and trace.count("query_contains") == 1
    assert "require generated queries" in trace and "skips" in trace and "pending" not in trace
    assert "DELETE" not in trace and "SELECT" not in trace
    assert "turns" in turns and "follow-up" in turns
    assert "client-managed" in turns and "pending" not in turns
    assert "2 questions per attempt (repeat 3, 6 questions total)" in turns
    assert "What about last year?" not in output.out + output.err
    assert "PRIVATE" not in output.out + output.err
