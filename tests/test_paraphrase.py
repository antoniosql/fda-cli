"""R41 model-assisted wording, using a local transport double."""

import json

import httpx2 as httpx
import pytest

from fda_cli.config import Config, JudgeConfig
from fda_cli.judge_usage import JudgeFailure
from fda_cli.judges.paraphrase import paraphrase

CONFIG = Config(
    version=1,
    agents={},
    judge=JudgeConfig(endpoint="https://judge.invalid/chat", model="demo", api_key_env="TEST_KEY"),
)
QUESTION = "¿Cuáles fueron las ventas netas de 2025?"
DEFINITION = "Ventas sin impuestos ni devoluciones."


async def test_selected_material_only(mock_judge_http, monkeypatch):
    # R41 scenario: Draft questions from a business metric
    monkeypatch.setenv("AZURE_CLIENT_SECRET", "fabric-secret")
    monkeypatch.setenv("TEST_KEY", "dedicated-secret")
    alternate = "¿A cuánto ascendieron las ventas netas de 2025?"

    def respond(request):
        assert str(request.url) == CONFIG.judge.endpoint
        assert request.headers["authorization"] == "Bearer dedicated-secret"
        assert b"fabric-secret" not in request.content
        _, prompt = json.loads(request.content)["messages"]
        assert json.loads(prompt["content"].splitlines()[-1]) == {
            "question": QUESTION,
            "definition": DEFINITION,
        }
        content = json.dumps({"question": f" {alternate} "})
        return httpx.Response(200, json={"choices": [{"message": {"content": content}}]})

    mock_judge_http(respond)
    assert await paraphrase(CONFIG, question=QUESTION, definition=DEFINITION) == alternate


@pytest.mark.parametrize(
    "content",
    [
        "PRIVATE",
        '{"question": " "}',
        '{"question": "What were sales?", "answer": "PRIVATE"}',
        '{"question": "Sales were PRIVATE."}',
        json.dumps({"question": "PRIVATE\x1b[2J?"}),
        json.dumps({"question": QUESTION}),
    ],
)
async def test_invalid_paraphrase(content, mock_judge_http):
    # R41 scenario: Missing or conflicting evidence
    mock_judge_http(
        lambda request: httpx.Response(200, json={"choices": [{"message": {"content": content}}]})
    )
    with pytest.raises(JudgeFailure, match="valid paraphrase") as exc:
        await paraphrase(CONFIG, question=QUESTION, definition=DEFINITION)
    assert "PRIVATE" not in str(exc.value)
