"""R29. Exercise the judge connection offline without model SDKs or a Fabric login."""

import json
from unittest.mock import AsyncMock

import httpx2 as httpx
import pytest
from pydantic import BaseModel

from fda_cli.assertions import EvalContext
from fda_cli.assertions.judge import LLMJudge
from fda_cli.cli import main
from fda_cli.config import JudgeConfig
from fda_cli.judge_usage import InvalidJudgement, JudgeFailure, ModelUsage, current_usage
from fda_cli.metrics import judge_hash
from fda_cli.reporters import markdown
from fda_cli.results import RunResult

HOSTED = "https://judge.example.com/gateway/v1/chat/completions"
LOCAL = "http://127.0.0.1:11434/api/chat"


@pytest.fixture
def no_fabric(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("unexpected Fabric access")

    monkeypatch.setattr("fda_cli.auth.make_credential", forbidden)
    monkeypatch.setattr("fda_cli.targets.mcp_remote.McpRemoteTarget", forbidden)


@pytest.mark.parametrize(
    "setting",
    [
        "endpoint: ${UNSET_TEST_ENDPOINT}\n  model: demo",
        "endpoint: https://example.com/chat\n  model: ${UNSET_TEST_MODEL}",
        "endpoint: https://example.com/chat\n  model: ' '",
        "endpoint: 'https://PRIVATE@judge.example.com/api'\n  model: demo",
        "endpoint: https://example.com/chat?token=PRIVATE\n  model: demo",
        "endpoint: file:///PRIVATE\n  model: demo",
        "endpoint: https://example.com/chat\n  model: demo\n  api_key_env: ${PRIVATE}",
        "endpoint: https://example.com/chat\n  model: demo\n  api_key: PRIVATE",
    ],
)
def test_missing_settings(setting, no_fabric, write, capsys, monkeypatch):
    # R29 scenario: Selection before connection
    monkeypatch.delenv("UNSET_TEST_ENDPOINT", raising=False)
    monkeypatch.delenv("UNSET_TEST_MODEL", raising=False)
    cfg = write(
        "fda-cli.yaml",
        "version: 1\nagents:\n  sales:\n    suites: tests\n    environments:\n"
        "      lab: {workspace_id: workspace, data_agent_id: demo}\n"
        f"judge:\n  {setting}\n",
    )
    write(
        "tests/core.yaml",
        "version: 1\nagent: sales\ncases:\n- id: demo\n  question: test\n"
        "  expect: [{llm_judge: {expected_answer: answer}}]\n",
    )
    if "UNSET_TEST" in setting:
        assert main(["validate", "--config", str(cfg)]) == 0
    assert main(["run", "--config", str(cfg), "--agent", "sales", "--env", "lab"]) == 2
    error = capsys.readouterr().err
    assert "judge" in error and "PRIVATE" not in error


@pytest.mark.parametrize("protocol", ["chat_completions", "ollama"])
def test_calibrate(protocol, tmp_path, write, monkeypatch, no_fabric, mock_judge_http, capsys):
    # R29 scenario: Hosted model with a dedicated credential
    # R29 scenario: Local model without a key
    local = protocol == "ollama"
    url = LOCAL if local else HOSTED
    monkeypatch.setenv("MODEL_NAME", "group/model:latest")
    monkeypatch.delenv("TEST_KEY", raising=False)
    if not local:
        monkeypatch.setenv("TEST_KEY", "dedicated-secret")
    cfg = write(
        "judge.yaml",
        "version: 1\nagents: {}\njudge:\n  model: ${MODEL_NAME}\n"
        f"  endpoint: {url}\n  protocol: {protocol}\n  api_key_env: TEST_KEY\n",
    )
    labelled = write(
        "review.yaml",
        """version: 1
criterion: Same facts
evaluators: [{llm_judge: {}}]
cases:
  - {id: test, question: Which?, expected_answer: A, answer: A, label: pass}
""",
    )
    requests = []

    def respond(request):
        requests.append(request)
        msg = {"content": "yes"}
        if local:
            return httpx.Response(
                200, json={"message": msg, "prompt_eval_count": 8, "eval_count": 2}
            )
        return httpx.Response(
            200, json={"choices": [{"message": msg}], "usage": {"total_tokens": 10}}
        )

    mock_judge_http(respond)
    out = tmp_path / "out"
    assert main(["calibrate", str(labelled), "--config", str(cfg), "--out", str(out)]) == 0
    [request] = requests
    assert request.method == "POST" and str(request.url) == url
    body = json.loads(request.content)
    assert body["model"] == "group/model:latest" and body["stream"] is False
    assert "dedicated-secret" not in str(body) and "label:" not in str(body)
    if local:
        assert "authorization" not in request.headers
        assert body["options"] == {"temperature": 0} and "temperature" not in body
    else:
        assert request.headers["authorization"] == "Bearer dedicated-secret"
        assert body["temperature"] == 0
    results = json.loads((out / "calibration.json").read_text("utf8"))
    assert results["model"] == "group/model:latest" and results["protocol"] == protocol
    assert results["usage"] == {"calls": 1, "tokens": 10}
    assert results["evaluators"]["llm_judge"]["records"][0]["status"] == "pass"
    captured = capsys.readouterr()
    text = captured.out + captured.err + "".join(p.read_text("utf8") for p in out.iterdir())
    assert "dedicated-secret" not in text and url not in text


class Score(BaseModel):
    score: int


@pytest.mark.parametrize("protocol", ["chat_completions", "ollama"])
@pytest.mark.parametrize("json_mode", [False, True])
async def test_generation_settings(protocol, json_mode, mock_judge_http, monkeypatch):
    # R29 scenario: Optional generation settings
    local = protocol == "ollama"
    cfg = JudgeConfig(
        model="local",
        endpoint=LOCAL if local else HOSTED,
        protocol=protocol,
        json_mode=json_mode,
        temperature=None,
    )
    monkeypatch.setenv("FDA_CLI_JUDGE_API_KEY", "not-requested")
    replies = iter(["yes", '{"score": 1}', '{"score": "1"}'])

    def respond(request):
        assert "authorization" not in request.headers
        body = json.loads(request.content)
        assert not {"temperature", "options"} & body.keys()
        if body["messages"][0]["role"] == "system":
            assert "JSON" in body["messages"][0]["content"]
            assert body.get("format") == ("json" if json_mode and local else None)
            assert body.get("response_format") == (
                {"type": "json_object"} if json_mode and not local else None
            )
        else:
            assert not {"format", "response_format"} & body.keys()
        msg = {"message": {"content": next(replies)}}
        return httpx.Response(200, json=msg if local else {"choices": [msg]})

    mock_judge_http(respond)
    judge = LLMJudge(cfg)
    try:
        assert await judge.complete("binary") == "yes"
        assert (await judge.structured("score", Score)).score == 1
        with pytest.raises(InvalidJudgement):
            await judge.structured("score", Score)
    finally:
        await judge.aclose()


@pytest.mark.parametrize("failure", [307, 401, 429, 503, "timeout", "wrong_protocol"])
async def test_failure_isolation(failure, mock_judge_http, monkeypatch):
    # R29 scenario: Service isolation
    monkeypatch.setattr("fda_cli.judges.client.asyncio.sleep", AsyncMock())
    attempts = []

    def respond(request):
        attempts.append(str(request.url))
        if failure == "timeout":
            raise httpx.ReadTimeout("PRIVATE")
        if failure == "wrong_protocol":
            return httpx.Response(200, json={"error": "PRIVATE"})
        if failure == 429 and len(attempts) > 1:
            return httpx.Response(200, json={"choices": [{"message": {"content": "maybe"}}]})
        return httpx.Response(
            failure, headers={"Location": "https://other.invalid"}, text="PRIVATE"
        )

    mock_judge_http(respond)
    judge = LLMJudge(JudgeConfig(endpoint=HOSTED, model="demo"), retries=1)
    usage = ModelUsage()
    token = current_usage.set(usage)
    try:
        if failure == 429:
            status, _ = await judge.grade(query="q", expected="a", actual="a")
            assert status == "unclear"
        else:
            with pytest.raises(JudgeFailure) as exc:
                await judge.complete("question")
            assert "PRIVATE" not in str(exc.value)
        n = 2 if failure in {429, 503, "timeout"} else 1
        assert attempts == [HOSTED] * n
        assert usage.calls == n and usage.tokens is None
    finally:
        current_usage.reset(token)
        await judge.aclose()


def test_identity_and_history(monkeypatch, make_case):
    # R29 scenario: Comparable judge identity
    cases = [make_case([{"llm_judge": {"expected_answer": "test"}}])]
    cfg = JudgeConfig(model="demo", endpoint=HOSTED, api_key_env="TEST_KEY")

    def identity(config, **kw):
        return judge_hash(EvalContext(judge=LLMJudge(config, **kw)), config, cases)

    monkeypatch.setenv("TEST_KEY", "old")
    original = identity(cfg)
    monkeypatch.setenv("TEST_KEY", "new")
    assert original and identity(cfg) == original
    assert identity(cfg, prompt="{query} {actual_answer} {expected_answer}") != original
    for changes in [
        {"model": "other"},
        {"endpoint": LOCAL},
        {"protocol": "ollama"},
        {"temperature": None},
    ]:
        assert identity(cfg.model_copy(update=changes)) != original
    for version in (1, 2):
        data = RunResult.from_dict(
            {
                "meta": {
                    "schema_version": version,
                    "agent": "sales",
                    "environment": "prod",
                    "mode": "remote",
                    "started_at": "t",
                    "judge_deployment": "historical-model",
                }
            }
        )
        assert "historical-model" in markdown.render(data, None)
        assert data.to_dict()["meta"]["judge_model"] == "historical-model"
