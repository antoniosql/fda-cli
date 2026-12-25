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
    else:
        assert result["usage"]["calls"] == 100
        assert len(seen) == 60
        records = load_calibration(source).cases
        assert seen == [
            (r.question, r.answer, r.expected_answer) for r in records for _ in range(3)
        ]
        assert all(len(e["records"]) == 20 for e in result["evaluators"].values())
        assert result["evaluators"]["geval.correctness"]["summary"]["false_rejection_rate"] == 1
