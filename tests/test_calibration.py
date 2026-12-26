import json
from pathlib import Path

import pytest

from fda_cli.calibration import render, summarise
from fda_cli.cli import main
from fda_cli.judge_usage import JudgeFailure, current_usage
from fda_cli.suite.calibration import load_calibration


def test_label_draft(quickstart_dir):
    # R28 scenario: Reviewed release set
    # R25 scenario: Correction of a misleading explanation
    data = load_calibration(quickstart_dir / "calibration.yaml")
    labels = {record.id: record.label for record in data.cases}
    assert len(labels) == 20
    assert labels["order-growth"] == "pass" and labels["unsupported-cause"] == "fail"
    assert set(labels.values()) == {"pass", "fail", "unclear"}


def test_agreement():
    # R28 scenario: A judge abstains on a decisive example
    records = [
        {"label": label, "status": status, "details": {}}
        for label, status, n in [
            ("pass", "pass", 9),
            ("pass", "fail", 1),
            ("fail", "fail", 6),
            ("fail", "pass", 1),
            ("fail", "unclear", 1),
            ("unclear", "unclear", 2),
        ]
        for _ in range(n)
    ]
    m = summarise(records)
    assert m["agreement"] == 15 / 18 and m["coverage"] == 17 / 18
    assert m["false_acceptance_rate"] == 1 / 8 and m["false_rejection_rate"] == 1 / 10
    assert m["matrix"]["unclear"]["unclear"] == 2


def test_missing_class():
    # R28 scenario: Missing class
    m = summarise([{"label": "pass", "status": "pass", "details": {}}])
    assert m["false_acceptance_rate"] is None
    report = render({"size": 1, "complete": True, "evaluators": {"judge": {"summary": m}}})
    assert "missing pass or fail" in report and "n/a" in report and "fewer than 20" in report


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("id: unsupported-cause", "id: order-growth"),
        ("label: pass", "label: invalid"),
        (
            "expected_answer: Order volume rose and average order value remained stable.",
            'expected_answer: ""',
        ),
        ("llm_judge: {}", "alien: {}"),
        ("threshold: 0.9", "threshold: 9"),
    ],
)
def test_bad_input(key, value, write, quickstart_dir, capsys):
    # R28 scenario: Invalid calibration input
    source = (quickstart_dir / "calibration.yaml").read_text("utf8")
    bad = write("bad.yaml", source.replace(key, value, 1))
    assert main(["calibrate", str(bad)]) == 2
    assert "bad.yaml:" in capsys.readouterr().err


@pytest.mark.parametrize("fail", [False, True])
def test_command(quickstart_dir, tmp_path, monkeypatch, capsys, fail):
    # R28 scenario: Common evidence for all evaluators
    # R28 scenario: Review cost and disagreements privately
    source = quickstart_dir / "calibration.yaml"
    out = tmp_path / "replay"
    seen = []

    class Judge:
        prompt = "test"
        model = "mock"

        async def grade(self, *, query, expected, actual, prompt=None):
            seen.append((query, actual, expected))
            return "pass", "SENSITIVE"

    class Adapter:
        def __init__(self, status):
            self.status = status
            self.settings = {"adapter": "stub"}

        async def score(self, query, actual, expected):
            if fail:
                current_usage.get().add(2, None)
                raise JudgeFailure("judge unavailable")
            seen.append((query, actual, expected))
            current_usage.get().add(2, 25)
            return self.status, "SENSITIVE"

    monkeypatch.setattr("fda_cli.cli._build_judge", lambda *a: Judge())
    monkeypatch.setattr("fda_cli.auth.make_credential", lambda *a: None)
    monkeypatch.setattr(
        "fda_cli.targets.mcp_remote.McpRemoteTarget", lambda *a, **kw: pytest.fail()
    )
    monkeypatch.setattr(
        "fda_cli.assertions.scored.prepare_scorers",
        lambda *a: {"geval.correctness": Adapter(0.1), "factual_correctness.f1": Adapter(1)},
    )
    monkeypatch.chdir(tmp_path)
    code = main(
        [
            "calibrate",
            str(source),
            "--out",
            str(out),
            "--config",
            str(quickstart_dir / "fda-cli.yaml"),
        ]
    )
    result = json.loads((out / "calibration.json").read_text("utf8"))
    report = (out / "calibration.md").read_text("utf8")
    assert result["complete"] is not fail and code == (3 if fail else 0)
    assert not Path(".fda-cli").exists() and not (out / "results.json").exists()
    assert "SENSITIVE" not in report + capsys.readouterr().out
    assert "Prices increased" not in report
    if fail:
        assert "incomplete" in report
        assert result["usage"] == {"calls": 3, "tokens": None}
        failed = result["evaluators"]["geval.correctness"]
        assert not failed["records"] and failed["summary"]["processed"] == 0
        assert failed["summary"]["judge_calls"] == 2 and failed["summary"]["tokens"] is None
        assert "2 judge calls · n/a tokens" in report
        assert result["evaluators"]["factual_correctness.f1"]["summary"]["judge_calls"] == 0
    else:
        assert result["usage"]["calls"] == 100
        assert len(seen) == 60
        records = load_calibration(source).cases
        assert seen == [
            (r.question, r.answer, r.expected_answer) for r in records for _ in range(3)
        ]
        assert all(len(e["records"]) == 20 for e in result["evaluators"].values())
        assert result["evaluators"]["geval.correctness"]["summary"]["false_rejection_rate"] == 1


@pytest.mark.parametrize("failed_tokens", [None, 12])
def test_interrupted_cost_preserves_completed_verdict(
    failed_tokens, write, tmp_path, monkeypatch, capsys
):
    # R28 scenario: Review cost and disagreements privately
    source = write(
        "review.yaml",
        """version: 1
criterion: Same facts
evaluators: [{llm_judge: {}}]
cases:
  - {id: first, question: Which?, expected_answer: A, answer: A, label: pass}
  - {id: second, question: Which?, expected_answer: B, answer: A, label: fail}
""",
    )
    config = write("config.yaml", "version: 1\nagents: {}\n")

    class Judge:
        prompt = "test"

        async def grade(self, *, query, expected, actual, prompt=None):
            if expected == "B":
                current_usage.get().add(2, failed_tokens)
                raise JudgeFailure("judge unavailable")
            current_usage.get().add(1, 8)
            return "pass", "SENSITIVE"

    monkeypatch.setattr("fda_cli.cli._build_judge", lambda *a: Judge())
    args = ["calibrate", str(source), "--config", str(config), "--out", str(tmp_path)]
    assert main(args) == 3
    result = json.loads((tmp_path / "calibration.json").read_text("utf8"))
    entry = result["evaluators"]["llm_judge"]
    assert [row["id"] for row in entry["records"]] == ["first"]
    summary = entry["summary"]
    assert summary["processed"] == summary["decisive"] == summary["matrix"]["pass"]["pass"] == 1
    assert summary["agreement"] == 1 and summary["human_fail"] == 0
    tokens = None if failed_tokens is None else 20
    assert result["usage"] == {"calls": 3, "tokens": tokens}
    assert summary["judge_calls"] == 3 and summary["tokens"] == tokens
    report = (tmp_path / "calibration.md").read_text("utf8")
    assert f"3 judge calls · {tokens if tokens is not None else 'n/a'} tokens" in report
    assert report in capsys.readouterr().out
