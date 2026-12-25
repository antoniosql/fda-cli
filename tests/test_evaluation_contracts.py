"""Check the published formats and comparison boundaries together."""

import json
from dataclasses import replace
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator
from pydantic import ValidationError
from ruamel.yaml import YAML

from fda_cli.assertions import EvalContext
from fda_cli.cli import main
from fda_cli.config import JudgeConfig
from fda_cli.metrics import case_hash, judge_hash
from fda_cli.suite.calibration import CalibrationSet
from fda_cli.suite.models import Case, Suite

ROOT = Path(__file__).resolve().parents[1]


def test_examples_and_schema(quickstart_dir):
    for name, file, model in [
        ("suite", "tests/agents/sales/core.yaml", Suite),
        ("calibration", "calibration.yaml", CalibrationSet),
    ]:
        saved = json.loads((ROOT / "schema" / f"{name}.v1.json").read_text("utf8"))
        schema = model.model_json_schema()
        assert saved == {
            **schema,
            "title": f"fda-cli {name} v1",
            "$schema": "https://json-schema.org/draft/2020-12/schema",
        }
        Draft202012Validator.check_schema(saved)
        Draft202012Validator(saved).validate(YAML(typ="safe").load(quickstart_dir / file))


def test_reference_and_modes():
    scored = {"factual_correctness": {"threshold": 0.7}}
    binary = {"llm_judge": {"expected_answer": "traditional"}}
    base = {"id": "example", "question": "How many?"}
    Case.model_validate({**base, "expect": [binary]})
    for value in [None, "", " "]:
        with pytest.raises(ValidationError, match="expected_answer"):
            Case.model_validate({**base, "expect": [binary, scored], "expected_answer": value})
    with pytest.raises(ValidationError, match="duplicate"):
        Case.model_validate({**base, "expected_answer": "One", "expect": [scored, scored]})


def test_comparison_fingerprints(make_case):
    a = make_case([{"geval": {"rubric": "correctness", "threshold": 0.8}}])
    b = make_case([{"geval": {"threshold": 0.8, "rubric": "correctness"}}])
    c = make_case([{"geval": {"threshold": 0.9, "rubric": "correctness"}}])
    assert case_hash(a) == case_hash(b) != case_hash(c)
    assert case_hash(a) != case_hash(replace(a, expected_answer="different"))

    class Judge:
        prompt = "example"
        model = "mock"

    class Adapter:
        def __init__(self):
            self.settings = {"steps": ["Check facts"], "version": "1.0"}

    adapter = Adapter()
    ctx = EvalContext(judge=Judge(), scorers={"geval.correctness": adapter})
    cfg = JudgeConfig(model="mock")
    before = judge_hash(ctx, cfg, [a])
    assert judge_hash(ctx, JudgeConfig(model="other"), [a]) != before
    assert judge_hash(ctx, cfg.model_copy(update={"json_mode": True}), [a]) != before
    adapter.settings["version"] = "1.1"
    assert judge_hash(ctx, cfg, [a]) != before


def test_reject_unknown_version(write, capsys):
    results = write("other.json", '{"meta":{"schema_version":999},"private":"SECRET"}')
    assert main(["report", str(results)]) == 2
    assert "SECRET" not in capsys.readouterr().err
