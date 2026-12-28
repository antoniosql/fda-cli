"""Opt-in metadata for equivalent questions in version 1 suites."""

from dataclasses import replace

import pytest
from jsonschema import Draft202012Validator
from pydantic import ValidationError

from fda_cli.assertions import EvalContext
from fda_cli.metrics import case_hash
from fda_cli.results import RunMeta, RunResult
from fda_cli.runner import Runner
from fda_cli.suite.models import Case, Suite, resolve
from fda_cli.targets import FakeTarget

BASE = {"id": "total", "question": "Order count?", "expect": [{"numeric": 10}]}


@pytest.mark.parametrize("language", ["en", "en-US", "es-419", "zh-Hant-TW", "eng"])
async def test_language_round_trip(language):
    # R44 scenario: Explicit variant metadata
    metadata = {"group": "order-count", "language": language}
    item = {**BASE, "consistency": metadata}
    Draft202012Validator(Case.model_json_schema()).validate(item)
    suite = Suite.model_validate({"version": 1, "agent": "sales", "cases": [item]})
    [case] = resolve(suite, "test.yaml")
    assert case.consistency.language == language
    assert case_hash(case) == case_hash(replace(case, consistency=None))
    target = FakeTarget({case.question: "10"})
    cases = await Runner(target, EvalContext()).run([case])
    saved = RunResult(RunMeta("sales", "test", "remote", "start"), cases).to_dict()
    assert saved["cases"][0]["consistency"] == metadata
    assert RunResult.from_dict(saved).cases[0].consistency == metadata
    del saved["cases"][0]["consistency"]
    assert RunResult.from_dict(saved).cases[0].consistency is None


@pytest.mark.parametrize(
    "metadata",
    [
        None,
        {},
        {"group": "x"},
        {"language": "es"},
        {"group": "hello world", "language": "en"},
        {"group": "x", "language": ""},
        {"group": "x", "language": "es_ES"},
        {"group": "x", "language": "en", "unknown": "test"},
    ],
)
def test_invalid_metadata(metadata):
    # R44 scenario: Explicit variant metadata
    item = {**BASE, "consistency": metadata}
    with pytest.raises(ValidationError):
        Case.model_validate(item)
    assert not Draft202012Validator(Case.model_json_schema()).is_valid(item)
