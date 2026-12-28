from pathlib import Path

import httpx2 as httpx
import pytest
from ruamel.yaml import YAML

from fda_cli.cli import main
from fda_cli.suite.benchmark import Draft
from fda_cli.suite.loader import load_suites

SOURCE = Path(__file__).resolve().parents[1] / "examples" / "benchmark" / "revenue.yaml"


@pytest.fixture(autouse=True)
def isolate(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("fda_cli.auth.make_credential", lambda *a: pytest.fail("Fabric auth"))
    monkeypatch.setattr(
        "fda_cli.targets.mcp_remote.McpRemoteTarget", lambda *a, **k: pytest.fail("MCP")
    )


def draft(*options, source=SOURCE, out="draft.yaml"):
    return main(["benchmark", "draft", str(source), "--out", out, *options])


def read(path="draft.yaml"):
    return YAML().load(Path(path).read_text("utf-8"))


def review(*args):
    return main(["benchmark", "review", "draft.yaml", *args])


def export(path="suite.yaml"):
    return main(["benchmark", "export", "draft.yaml", "--out", str(path)])


def save(data):
    YAML().dump(data, Path("draft.yaml"))


@pytest.mark.parametrize("use_model", [False, True])
def test_draft_questions(use_model, write, mock_judge_http, capsys):
    # R41 scenario: Draft questions from a business metric
    requests = []

    def handler(request):
        requests.append(request)
        assert request.url.host == "model.example"
        assert b"10000000" not in request.content and b"row 7" not in request.content
        data = {"message": {"content": '{"question":"What was the restated figure?"}'}}
        return httpx.Response(200, json={"choices": [data]})

    mock_judge_http(handler)
    write(
        "fda-cli.yaml",
        "version: 1\nagents: {}\njudge: {endpoint: https://model.example/chat, model: small}\n",
    )
    assert draft(*(["--use-model"] if use_model else [])) == 0
    assert len(requests) == (2 if use_model else 0)
    assert "10000000" not in capsys.readouterr().out
    assert not load_suites([Path("draft.yaml")]).ok
    result = Draft.model_validate(read())
    base, alternate, spain, _ = result.candidates
    assert base.id == "q2-revenue" and alternate.id == "q2-revenue-alt"
    assert base.numeric == alternate.numeric and base.question != alternate.question
    assert "Q2 2025" in base.question and "EUR" in base.question
    assert ("restated" in alternate.question) == use_model
    assert all(c.state == "pending" for c in result.candidates)
    assert result.supporting_rows(base)[0].value == 10000000
    assert not result.supporting_rows(spain)


def test_invalid_model_output_is_not_evidence(write, mock_judge_http, capsys):
    write(
        "fda-cli.yaml",
        "version: 1\nagents: {}\njudge: {endpoint: https://model.example/chat, model: small}\n",
    )
    response = {"message": {"content": '{"question":"How much?","value":123456789}'}}
    mock_judge_http(lambda request: httpx.Response(200, json={"choices": [response]}))
    assert draft("--use-model") == 3
    assert not Path("draft.yaml").exists()
    assert "123456789" not in capsys.readouterr().err


def test_model_requires_separate_credentials(write, mock_judge_http):
    write(
        "fda-cli.yaml",
        "version: 1\nagents: {}\njudge:\n  endpoint: https://model.example/chat\n"
        "  model: small\n  api_key_env: AZURE_CLIENT_SECRET\n",
    )
    mock_judge_http(lambda request: pytest.fail("unexpected model request"))
    assert draft("--use-model") == 2
    assert not Path("draft.yaml").exists()


def test_missing_and_conflicting_evidence(capsys):
    # R41 scenario: Missing or conflicting evidence
    assert draft() == 0
    assert review() == 0
    output = capsys.readouterr().out
    assert "Finance Q2 report" in output and "10000000" in output
    assert "missing evidence" in output and "q2-spain [pending]" in output
    assert review("--approve", "q2-spain") == 2
    data = read()
    data["evidence"].append({**data["evidence"][0], "source": "other", "value": 9500000})
    save(data)
    assert review("--approve", "q2-revenue") == 2
    assert "conflicting evidence" in capsys.readouterr().err
    assert all(c["state"] == "pending" for c in read()["candidates"])

    data["evidence"][1]["scope"] = {
        "metric": "net revenue",
        "period": "Q2 2025",
        "unit": "EUR",
        "filters": ["Spain"],
    }
    save(data)
    assert review("--approve", "q2-spain") == 0
    assert review("--reject", "q2-revenue") == 0
    assert review("--defer", "q2-revenue-alt") == 0
    assert review("--approve", "unknown") == 2
    assert [c["state"] for c in read()["candidates"]] == [
        "rejected",
        "deferred",
        "approved",
        "pending",
    ]


@pytest.mark.parametrize("field", ["question", "numeric", "evidence", "revision"])
def test_edit_requires_reapproval(field, capsys):
    # R41 scenario: Recheck edited cases
    assert draft() == 0
    assert review("--approve", "q2-revenue") == 0
    assert review("--approve", "q2-revenue-alt") == 0
    data = read()
    candidate = data["candidates"][0]
    if field == "numeric":
        candidate["numeric"]["abs_tol"] = 0.01
    elif field == "evidence":
        data["evidence"][0]["source"] = "Restored report"
    else:
        candidate[field] = "Edited"
    save(data)
    assert review() == 0
    output = capsys.readouterr().out
    assert "q2-revenue [pending]" in output
    assert ("q2-revenue-alt [pending]" in output) == (field == "evidence")
    if field == "evidence":
        assert export() == 2
        assert not Path("suite.yaml").exists()
    else:
        assert export() == 0
        assert [c["id"] for c in read("suite.yaml")["cases"]] == ["q2-revenue-alt"]
    if field == "revision":
        assert review("--approve", "q2-revenue") == 2
    else:
        assert review("--approve", "q2-revenue") == 0
        assert review() == 0
        assert "q2-revenue [approved]" in capsys.readouterr().out


def test_export_with_mixed_decisions(write, capsys):
    # R41 scenario: Export a reviewed benchmark
    source = write("material.yaml", SOURCE.read_text("utf-8"))
    baseline = write(".fda-cli/baselines/sales.json", "untouched")
    initial = source.read_bytes()
    assert draft(source=source) == 0
    assert export() == 2
    assert not Path("suite.yaml").exists()
    data = read()
    data["candidates"][1]["question"] = "What was originally reported for Q2 2025?"
    data["candidates"][1]["numeric"]["abs_tol"] = 0.01
    save(data)
    assert review("--approve", "q2-revenue") == 0
    assert review("--approve", "q2-revenue-alt") == 0
    assert review("--reject", "q2-spain-alt") == 0
    draft_path = Path("draft.yaml")
    private = draft_path.read_bytes()
    assert export() == 0
    assert draft_path.read_bytes() == private
    suite = Path("suite.yaml")
    assert main(["validate", str(suite)]) == 0
    loaded = load_suites([suite])
    assert loaded.ok
    first, second = loaded.cases
    assert (first.id, second.id) == ("q2-revenue", "q2-revenue-alt")
    assert first.agent == "sales" and first.expect[0].numeric.value == 10000000
    assert second.expect[0].numeric.scope.period == "Q2 2025"
    assert second.expect[0].numeric.abs_tol == 0.01
    assert second.question == "What was originally reported for Q2 2025?"
    assert "Finance Q2 report" not in suite.read_text("utf-8")
    assert "10000000" not in capsys.readouterr().out

    original = suite.read_bytes()
    assert review("--defer", "q2-revenue") == 0
    assert export() == 2
    assert export("different.yaml") == 0
    assert [c["id"] for c in read("different.yaml")["cases"]] == ["q2-revenue-alt"]
    assert suite.read_bytes() == original
    assert draft_path.read_bytes() != private
    private = draft_path.read_bytes()
    assert draft(out="suite.yaml") == export("draft.yaml") == export(source) == 2
    assert suite.read_bytes() == original and draft_path.read_bytes() == private
    assert source.read_bytes() == initial and baseline.read_text("utf-8") == "untouched"


def test_no_manual_state_bypass_or_duplicate_ids(capsys):
    # R41 scenario: Export a reviewed benchmark
    assert draft() == 0
    data = read()
    data["candidates"][0]["state"] = "approved"
    save(data)
    assert export() == 2
    assert review("--approve", "q2-revenue") == 0
    data = read()
    data["candidates"][1]["id"] = data["candidates"][0]["id"]
    save(data)
    assert export() == 2
    assert "duplicate case id" in capsys.readouterr().err
    assert not Path("suite.yaml").exists()


@pytest.mark.parametrize(
    ("before", "after"),
    [
        ("q2-spain", "q2-revenue-alt"),
        ("10000000", ".inf"),
        ("10000000", "true"),
        ("10000000", "2025-02-31"),
        ("value: 10000000", "agent_answer: 10000000"),
        ("source: Finance", "source: [Finance"),
    ],
)
def test_invalid_local_material(write, capsys, before, after):
    source = write("bad.yaml", SOURCE.read_text("utf-8").replace(before, after))
    assert draft(source=source) == 2
    assert "bad.yaml:" in capsys.readouterr().err
    assert not Path("draft.yaml").exists()
