"""Use real SDK envelopes with synthetic failures and no live credentials."""

import json
from types import SimpleNamespace

import httpx2 as httpx
import pytest

from fda_cli.cli import main
from fda_cli.targets import FakeTarget


@pytest.fixture
def command(write, tmp_path, monkeypatch):
    config = write(
        "fda-cli.yaml",
        """version: 1
agents:
  sales:
    suites: cases
    environments:
      lab: {workspace_id: workspace, data_agent_id: demo, mcp_url: https://mcp.invalid/test}
run: {retries: 0}
""",
    )
    write(
        "cases/core.yaml",
        "version: 1\nagent: sales\ncases:\n- id: total\n  question: Count\n"
        "  severity: critical\n  expect: [{numeric: 19}]\n",
    )
    credential = SimpleNamespace(get_token=lambda scope: SimpleNamespace(token="PRIVATE"))
    monkeypatch.setattr("fda_cli.auth.make_credential", lambda method: credential)
    return [
        "run",
        "--config",
        str(config),
        "--agent",
        "sales",
        "--env",
        "lab",
        "--out",
        str(tmp_path / "out"),
    ]


@pytest.mark.parametrize(
    ("failure", "message"),
    [
        (401, "authentication"),
        (403, "permissions"),
        (404, "publish"),
        (429, "run.concurrency"),
        ("CapacityNotActive: capacity PRIVATE is not active", "capacity is inactive"),
        ("No tables are selected. PRIVATE", "select a table"),
        ("The agent is not published. PRIVATE", "publish"),
        ("unexpected PRIVATE", "fabric tool error"),
    ],
)
def test_fabric_errors(command, failure, message, mock_judge_http, capsys, tmp_path):
    # R36 scenario: Actionable failure
    def respond(request):
        if isinstance(failure, int):
            return httpx.Response(failure, text="PRIVATE")
        body = json.loads(request.content)
        error = {"code": -32601, "message": failure}
        return httpx.Response(200, json={"jsonrpc": "2.0", "id": body["id"], "error": error})

    mock_judge_http(respond)
    assert main(command) == 3
    captured = capsys.readouterr()
    assert message in captured.err.lower()
    evidence = "".join(f.read_text("utf-8") for f in (tmp_path / "out").iterdir())
    assert "PRIVATE" not in captured.err + captured.out + evidence


def test_fabric_credentials(command, monkeypatch, capsys):
    # R36 scenario: Actionable failure
    def unavailable(scope):
        raise RuntimeError("PRIVATE")

    monkeypatch.setattr(
        "fda_cli.auth.make_credential", lambda method: SimpleNamespace(get_token=unavailable)
    )
    assert main(command) == 3
    err = capsys.readouterr().err
    assert "az login" in err and "PRIVATE" not in err


def test_wrong_answer_is_a_check_failure(command, monkeypatch, capsys):
    # R36 scenario: Actionable failure
    monkeypatch.setattr(
        "fda_cli.targets.mcp_remote.McpRemoteTarget",
        lambda *args, **kwargs: FakeTarget({"Count": "PRIVATE 12"}),
    )
    assert main(command) == 1
    captured = capsys.readouterr()
    assert "numeric" in captured.out and "results.json" in captured.out
    assert "PRIVATE" not in captured.err + captured.out


@pytest.mark.parametrize("file", ["fda-cli.yaml", "cases/core.yaml"])
def test_yaml_errors_do_not_quote_source(command, file, write, capsys):
    # R36 scenario: Actionable failure
    write(file, "version: 1\ninvalid: [PRIVATE\n")
    assert main(command) == 2
    err = capsys.readouterr().err
    assert "YAML" in err and "PRIVATE" not in err


def test_config_errors_precede_remote_access(command, write, capsys, monkeypatch):
    # R36 scenario: Actionable failure
    monkeypatch.setattr("fda_cli.auth.make_credential", lambda method: pytest.fail())
    invalid = write("baseline.json", "{PRIVATE}")
    assert main([*command, "--baseline", str(invalid)]) == 2
    err = capsys.readouterr().err
    assert "baseline" in err and "PRIVATE" not in err
    write(
        "fda-cli.yaml",
        "version: 1\nagents:\n  sales:\n    suites: cases\n    environments:\n"
        "      lab: {workspace_id: '', data_agent_id: demo}\n",
    )
    assert main(command) == 2
    assert "--env-file" in capsys.readouterr().err


def test_invalid_mcp_url_is_redacted(command, tmp_path, capsys, monkeypatch):
    # R36 scenario: Actionable failure
    monkeypatch.setattr("fda_cli.auth.make_credential", lambda method: pytest.fail())
    config = tmp_path / "fda-cli.yaml"
    config.write_text(
        config.read_text("utf-8").replace(
            "https://mcp.invalid", "https://user:PRIVATE@mcp.invalid"
        ),
        "utf-8",
    )
    assert main(command) == 2
    err = capsys.readouterr().err
    assert "MCP endpoint" in err and "PRIVATE" not in err


def test_malformed_reference_does_not_replace_baseline(write, tmp_path, capsys):
    # R36 scenario: Actionable failure
    old = write("baselines/sales.json", "original")
    invalid = write("results.json", '{"meta":{"agent":"sales"},"cases":["PRIVATE"]}')
    args = ["baseline", "update", "--from", str(invalid), "--dir", str(tmp_path / "baselines")]
    assert main(args) == 2
    err = capsys.readouterr().err
    assert "baseline" in err and "PRIVATE" not in err
    assert old.read_text("utf-8") == "original"
