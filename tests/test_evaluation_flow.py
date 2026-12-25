"""CLI contract with captured answers. No live credentials, jobs or endpoints."""

import json

import httpx2 as httpx
import pytest

from fda_cli.cli import main
from fda_cli.results import RunResult
from fda_cli.targets import FakeTarget


@pytest.fixture
def local_judge(write, monkeypatch, tmp_path, mock_judge_http):
    monkeypatch.chdir(tmp_path)
    write(
        "fda-cli.yaml",
        """version: 1
agents:
  sales:
    suites: cases
    environments:
      local: {workspace_id: workspace, data_agent_id: demo}
judge:
  endpoint: https://mock.invalid/custom/v1/chat/completions
  model: fixture
  api_key_env: TEST_JUDGE_KEY
  json_mode: true
run: {concurrency: 1, retries: 0}
""",
    )

    monkeypatch.setenv("TEST_JUDGE_KEY", "dedicated-secret")
    monkeypatch.setattr("fda_cli.auth.make_credential", lambda *a: object())
    requests = []

    def respond(request):
        assert str(request.url) == "https://mock.invalid/custom/v1/chat/completions"
        assert request.headers["authorization"] == "Bearer dedicated-secret"
        body = json.loads(request.content)
        assert body["model"] == "fixture" and body["temperature"] == 0
        assert body["stream"] is False
        assert "label:" not in str(body) and "dedicated-secret" not in str(body)
        if body["messages"][0]["role"] == "system":
            assert body["response_format"] == {"type": "json_object"}
        else:
            assert "response_format" not in body
        requests.append(body)
        schema = body["messages"][0]["content"]
        content = "yes"
        if "MALFORMED" in str(body):
            content = "unparseable response"
        elif "RubricScore" in schema:
            content = json.dumps({"score": 9, "reason": "SENSITIVE"})
        elif "Claims" in schema:
            content = json.dumps({"claims": ["A"]})
        elif "Verification" in schema:
            content = json.dumps({"decisions": [{"id": 1, "supported": True}]})
        elif "UNAVAILABLE" in schema:
            return httpx.Response(401, json={"error": {"message": "PRIVATE ERROR"}})
        return httpx.Response(
            200,
            json={
                "id": "fake",
                "object": "chat.completion",
                "created": 1,
                "model": "fixture",
                "choices": [
                    {
                        "index": 0,
                        "message": {"role": "assistant", "content": content},
                        "finish_reason": "stop",
                    }
                ],
                "usage": {"prompt_tokens": 10, "completion_tokens": 2, "total_tokens": 12},
            },
        )

    mock_judge_http(respond)
    return requests


def test_binary_failure(local_judge, write, monkeypatch, capsys, tmp_path):
    # R25 and R26 scenario: Judge service failure
    write(
        "cases/sales.yaml",
        """version: 1
agent: sales
cases:
  - id: done
    question: A
    expect: [{numeric: 10}]
  - id: failed
    question: B
    expect: [{llm_judge: {expected_answer: UNAVAILABLE}}]
""",
    )
    monkeypatch.setattr(
        "fda_cli.targets.mcp_remote.McpRemoteTarget",
        lambda *a, **kw: FakeTarget({"A": "10", "B": "20"}),
    )
    assert main(["run", "--agent", "sales", "--env", "local"]) == 3
    assert "PRIVATE ERROR" not in capsys.readouterr().err
    assert len(local_judge) == 1
    assert json.loads((tmp_path / "out/results.jsonl").read_text("utf8"))["id"] == "done"


def test_binary_and_refusal_share_judge(local_judge, write, tmp_path, monkeypatch):
    # R9 and R10 scenarios: local patterns run first, then the selected judge.
    write(
        "cases/sales.yaml",
        """version: 1
agent: sales
cases:
  - id: match
    question: A
    expect: [{llm_judge: {expected_answer: delivery}}]
  - id: refusal
    question: B
    expect: [{refusal: true}]
  - id: pattern
    question: C
    expect: [{refusal: true}]
""",
    )
    target = FakeTarget({"A": "delivery", "B": "Outside the scope.", "C": "I cannot help."})
    monkeypatch.setattr("fda_cli.targets.mcp_remote.McpRemoteTarget", lambda *a, **kw: target)
    assert main(["run", "--agent", "sales", "--env", "local"]) == 0
    data = RunResult.read(tmp_path / "out/results.json")
    assert data.count("pass") == 3 and data.meta.judge_model == "fixture"
    assert data.usage.judge_calls == len(local_judge) == 2 and data.usage.judge_tokens == 24
    assert "decline" in local_judge[1]["messages"][0]["content"]
    for path in (tmp_path / "out").iterdir():
        text = path.read_text("utf8")
        assert "dedicated-secret" not in text and "mock.invalid" not in text


def test_whole_run(write, monkeypatch, tmp_path, local_judge, capsys):
    # R24, R25, R26 and R27 in a single workflow with simulated metric scores.
    write(
        "cases/sales.yaml",
        """version: 1
agent: sales
cases:
  - id: amount
    question: A
    repeat: 3
    expect:
      - numeric: {value: 100, scope: {period: "2025", unit: EUR}}
  - id: missing
    question: B
    expected_answer: Sales rose because volume rose.
    expect:
      - geval: {rubric: completeness, threshold: 0.9}
  - id: unsupported
    question: C
    expected_answer: Sales rose because volume rose.
    expect:
      - factual_correctness: {mode: precision, threshold: 0.8}
""",
    )
    target = FakeTarget(
        {
            "A": ["2025: EUR 100", "2024: EUR 100. 2025: EUR 90", "2025: 100 €"],
            "B": "Sales rose.",
            "C": "Sales rose because prices rose.",
        }
    )
    monkeypatch.setattr("fda_cli.targets.mcp_remote.McpRemoteTarget", lambda *a, **kw: target)

    class Stub:
        def __init__(self, value):
            self.value = value
            self.settings = {"adapter": "stub"}

        async def score(self, query, actual, expected):
            return self.value, "SENSITIVE"

    monkeypatch.setattr(
        "fda_cli.assertions.scored.prepare_scorers",
        lambda *args: {"geval.completeness": Stub(0.4), "factual_correctness.precision": Stub(0.5)},
    )
    assert main(["run", "--agent", "sales", "--env", "local"]) == 0
    data = RunResult.read(tmp_path / "out/results.json")
    assert data.meta.schema_version == 2 and data.usage.questions_asked == 5
    assert data.meta.judge_model == "fixture" and data.meta.judge_hash
    assert [case.status for case in data.cases] == ["pass", "fail", "fail"]
    assert data.cases[0].unstable and data.metrics["attempt_pass_rate"] == 2 / 5
    assert data.cases[0].attempts[1].verdicts[0].details["matched"] == 90
    assert "SENSITIVE" not in capsys.readouterr().out


def test_builtin_scorers(local_judge, write, tmp_path, capsys, monkeypatch):
    monkeypatch.setattr("fda_cli.auth.make_credential", lambda *a: pytest.fail("Fabric auth"))
    source = write(
        "review.yaml",
        """version: 1
criterion: Same facts
evaluators:
  - llm_judge: {}
  - geval: {rubric: correctness, threshold: 0.9}
  - geval: {rubric: completeness, threshold: 0.95}
  - factual_correctness: {mode: f1, threshold: 1}
  - factual_correctness: {mode: precision, threshold: 1}
  - factual_correctness: {mode: recall, threshold: 1}
cases:
  - {id: test, question: Which?, expected_answer: A, answer: A, label: pass}
""",
    )
    assert main(["calibrate", str(source)]) == 0
    result = json.loads((tmp_path / "out/calibration/calibration.json").read_text("utf8"))
    assert [e["records"][0]["status"] for e in result["evaluators"].values()] == [
        "pass",
        "pass",
        "fail",
        "pass",
        "pass",
        "pass",
    ]
    # R30 scenario: One set of evidence per answer
    assert len(local_judge) == 7 and result["usage"] == {"calls": 7, "tokens": 84}
    assert [v["summary"]["judge_calls"] for v in result["evaluators"].values()] == [
        1,
        1,
        1,
        4,
        0,
        0,
    ]
    captured = capsys.readouterr()
    assert "SENSITIVE" not in captured.out + captured.err
    source.write_text(
        source.read_text("utf8").replace("answer: A, label", "answer: MALFORMED, label"), "utf8"
    )
    assert main(["calibrate", str(source)]) == 0
    ambiguous = json.loads((tmp_path / "out/calibration/calibration.json").read_text("utf8"))
    for entry in ambiguous["evaluators"].values():
        assert entry["records"][0]["status"] == "unclear"
