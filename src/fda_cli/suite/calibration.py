"""Separate R28 input format. Human decisions stay outside the resolved cases."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic import ConfigDict, Field, ValidationError, model_validator
from ruamel.yaml import YAML
from ruamel.yaml.error import YAMLError

from fda_cli.config import ConfigError
from fda_cli.suite.loader import Problem, _format_error, _line_of
from fda_cli.suite.models import (
    CASE_ID_PATTERN,
    AssertionSpec,
    Case,
    FactualSpec,
    GEvalSpec,
    JudgeSpec,
    Label,
    ResolvedCase,
    StrictModel,
    Suite,
    resolve,
)


class BinaryJudge(StrictModel):
    """Use the configured prompt for each record."""


class Evaluator(StrictModel):
    model_config = ConfigDict(json_schema_extra={"minProperties": 1, "maxProperties": 1})
    llm_judge: BinaryJudge | None = None
    geval: GEvalSpec | None = None
    factual_correctness: FactualSpec | None = None

    @model_validator(mode="after")
    def _single(self) -> Evaluator:
        if len(self.model_fields_set) != 1 or all(v is None for _, v in self):
            raise ValueError("use one evaluator per entry")
        return self

    @property
    def name(self) -> str:
        score = self.geval or self.factual_correctness
        return score.metric_id if score else "llm_judge"

    def assertion(self, expected: str) -> AssertionSpec:
        if self.llm_judge is not None:
            return AssertionSpec(llm_judge=JudgeSpec(expected_answer=expected))
        return AssertionSpec.model_validate(self.model_dump(exclude_none=True))


class Record(StrictModel):
    id: str = Field(pattern=CASE_ID_PATTERN)
    question: Label
    expected_answer: Label
    answer: str
    label: Literal["pass", "fail", "unclear"]


class CalibrationSet(StrictModel):
    version: Literal[1]
    criterion: Label
    evaluators: list[Evaluator] = Field(min_length=1)
    cases: list[Record] = Field(min_length=1)

    def resolve(self, path: Path) -> list[ResolvedCase]:
        suite = Suite(
            version=1,
            agent="calibration",
            cases=[
                Case(
                    id=r.id,
                    question=r.question,
                    expected_answer=r.expected_answer,
                    expect=[e.assertion(r.expected_answer) for e in self.evaluators],
                )
                for r in self.cases
            ],
        )
        return resolve(suite, str(path))


def load_calibration(path: Path) -> CalibrationSet:
    try:
        raw = YAML(typ="rt").load(path.read_text(encoding="utf-8"))
        dataset = CalibrationSet.model_validate(raw)
    except ValidationError as exc:
        problems = [
            str(Problem(str(path), _line_of(raw, e["loc"]) or 1, _format_error(dict(e))))
            for e in exc.errors()
        ]
        raise ConfigError("\n".join(problems)) from None
    except YAMLError as exc:
        line = getattr(getattr(exc, "problem_mark", None), "line", 0) + 1
        raise ConfigError(f"{path}:{line}: invalid calibration YAML") from None
    except (OSError, UnicodeError):
        raise ConfigError(f"cannot read calibration file {path}") from None
    for field, items in (
        ("cases", [c.id for c in dataset.cases]),
        ("evaluators", [e.name for e in dataset.evaluators]),
    ):
        seen = set()
        for i, key in enumerate(items):
            if key in seen:
                where = _line_of(raw, [field, i])
                raise ConfigError(f"{path}:{where}: duplicate {field}.{i} entry")
            seen.add(key)
    return dataset
