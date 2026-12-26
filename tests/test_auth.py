"""Use synthetic Azure identities and an in-memory MCP endpoint for R4, R35 and R38."""

import json
from types import SimpleNamespace
from unittest.mock import Mock, call

import httpx2 as httpx
import pytest
from azure import identity

from fda_cli.auth import FABRIC_SCOPE, make_credential
from fda_cli.cli import main
from fda_cli.results import RunResult


@pytest.fixture(autouse=True)
def isolate_credentials(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("unexpected credential fallback")

    monkeypatch.setattr(identity, "DefaultAzureCredential", forbidden)
    monkeypatch.setattr(identity, "AzureCliCredential", forbidden)
    monkeypatch.setattr(identity, "EnvironmentCredential", forbidden)
    monkeypatch.setattr(identity, "ClientSecretCredential", forbidden)
    monkeypatch.setattr(identity, "CertificateCredential", forbidden)
    monkeypatch.setenv("AZURE_TENANT_ID", "test-tenant")
    monkeypatch.setenv("AZURE_CLIENT_ID", "test-app")
    monkeypatch.setenv("AZURE_CLIENT_SECRET", "PRIVATE-secret")
    monkeypatch.setenv("AZURE_CLIENT_CERTIFICATE_PATH", "")
    monkeypatch.setenv("AZURE_USERNAME", "PRIVATE-user")
    monkeypatch.setenv("AZURE_PASSWORD", "PRIVATE-password")


@pytest.fixture
def command(write, tmp_path):
    def build(method, expected):
        cfg = write(
            f"{method}.yaml",
            f"""version: 1
auth: {{method: {method}}}
agents:
  sales:
    suites: {method}
    environments:
      lab: {{workspace_id: workspace, data_agent_id: demo, mcp_url: https://mcp.invalid/test}}
run: {{retries: 0}}
""",
        )
        write(
            f"{method}/cases.yaml",
            "version: 1\nagent: sales\ncases:\n- id: count\n  question: Count orders.\n"
            f"  severity: critical\n  expect: [{{numeric: {expected}}}]\n",
        )
        out = tmp_path / "out" / method
        args = ["run", "--config", str(cfg), "--agent", "sales", "--env", "lab", "--out", str(out)]
        return args, out

    return build


def test_distinct_identities_on_same_agent(command, monkeypatch, mock_judge_http, capsys):
    # R4 scenario: Expired token
    # R35 scenario: Renew a rejected credential
    # R38 scenario: Application credentials
    user = Mock()
    user.get_token.return_value = SimpleNamespace(token="PRIVATE-user")
    app = Mock()
    app.get_token.side_effect = [
        SimpleNamespace(token="PRIVATE-expired"),
        SimpleNamespace(token="PRIVATE-app"),
    ]
    monkeypatch.setattr(identity, "AzureCliCredential", lambda: user)
    secret = Mock(return_value=app)
    monkeypatch.setattr(identity, "ClientSecretCredential", secret)
    answers = {"Bearer PRIVATE-user": "full 19", "Bearer PRIVATE-app": "limited 9"}
    calls = []

    def respond(request):
        assert str(request.url) == "https://mcp.invalid/test"
        token = request.headers["authorization"]
        msg = json.loads(request.content)
        if token == "Bearer PRIVATE-expired":
            assert msg["method"] == "initialize"
            return httpx.Response(401)
        if msg["method"] == "initialize":
            result = {
                "protocolVersion": msg["params"]["protocolVersion"],
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "test", "version": "1"},
            }
        elif msg["method"] == "notifications/initialized":
            return httpx.Response(202)
        elif msg["method"] == "tools/list":
            schema = {"type": "object", "properties": {"question": {"type": "string"}}}
            result = {"tools": [{"name": "ask", "inputSchema": schema}]}
        else:
            assert msg["method"] == "tools/call"
            assert msg["params"]["arguments"] == {"question": "Count orders."}
            calls.append(token)
            result = {"content": [{"type": "text", "text": answers[token]}]}
        return httpx.Response(200, json={"jsonrpc": "2.0", "id": msg["id"], "result": result})

    mock_judge_http(respond)
    for method, expected, answer in [("cli", 19, "full 19"), ("service_principal", 9, "limited 9")]:
        args, out = command(method, expected)
        assert main(args) == 0
        result = RunResult.read(out / "results.json")
        assert result.cases[0].attempts[0].answer == answer
        assert result.usage.questions_asked == 1 and result.usage.judge_calls == 0
        captured = capsys.readouterr()
        public = captured.out + captured.err
        public += (out / "report.md").read_text("utf8") + (out / "junit.xml").read_text("utf8")
        assert all(value not in public for value in answers.values())
        files = "".join(p.read_text("utf8") for p in out.iterdir())
        assert "PRIVATE" not in public + files
        assert all(other not in files for other in answers.values() if other != answer)
    assert calls == list(answers)
    user.get_token.assert_called_once_with(FABRIC_SCOPE)
    secret.assert_called_once_with(
        tenant_id="test-tenant", client_id="test-app", client_secret="PRIVATE-secret"
    )
    assert app.get_token.call_args_list == [call(FABRIC_SCOPE), call(FABRIC_SCOPE)]


@pytest.mark.parametrize(("setting", "send_chain"), [("true", True), ("false", False)])
def test_certificate_application(monkeypatch, setting, send_chain):
    # R38 scenario: Application credentials
    monkeypatch.delenv("AZURE_CLIENT_SECRET")
    monkeypatch.setenv("AZURE_CLIENT_CERTIFICATE_PATH", "synthetic.pem")
    monkeypatch.setenv("AZURE_CLIENT_CERTIFICATE_PASSWORD", "PRIVATE-passphrase")
    monkeypatch.setenv("AZURE_CLIENT_SEND_CERTIFICATE_CHAIN", setting)
    certificate = Mock()
    monkeypatch.setattr(identity, "CertificateCredential", certificate)
    assert make_credential("service_principal") is certificate.return_value
    certificate.assert_called_once_with(
        tenant_id="test-tenant",
        client_id="test-app",
        certificate_path="synthetic.pem",
        password="PRIVATE-passphrase",
        send_certificate_chain=send_chain,
    )


@pytest.mark.parametrize("missing", ["AZURE_CLIENT_SECRET", "AZURE_TENANT_ID", "AZURE_CLIENT_ID"])
def test_incomplete_app_settings(command, monkeypatch, mock_judge_http, capsys, missing):
    # R38 scenario: No application credentials
    if missing == "AZURE_CLIENT_SECRET":
        # A username, password and client ID would otherwise be enough for EnvironmentCredential.
        monkeypatch.delenv(missing)
        monkeypatch.delenv("AZURE_CLIENT_CERTIFICATE_PATH")
    else:
        monkeypatch.setenv(missing, "  ")
    with pytest.raises(identity.CredentialUnavailableError) as error:
        make_credential("service_principal")
    assert "PRIVATE" not in str(error.value)
    mock_judge_http(lambda request: pytest.fail("unexpected request without app credentials"))
    args, out = command("service_principal", 9)
    assert main(args) == 3
    captured = capsys.readouterr()
    assert missing in captured.err
    assert "PRIVATE" not in captured.err + captured.out
    assert not out.exists()


def test_unavailable_app_credentials_never_use_cli(command, monkeypatch, mock_judge_http, capsys):
    # R36 scenario: Actionable failure
    # R38 scenario: No application credentials
    app = Mock()
    app.get_token.side_effect = identity.CredentialUnavailableError("PRIVATE")
    monkeypatch.setattr(identity, "ClientSecretCredential", Mock(return_value=app))
    mock_judge_http(lambda request: pytest.fail("unexpected request without app credentials"))
    args, out = command("service_principal", 9)
    assert main(args) == 3
    app.get_token.assert_called_once_with(FABRIC_SCOPE)
    captured = capsys.readouterr()
    assert "authentication" in captured.err.lower()
    files = "".join(p.read_text("utf8") for p in out.iterdir())
    assert "PRIVATE" not in captured.err + captured.out + files
