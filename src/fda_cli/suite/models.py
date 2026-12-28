"""Suite schema (spec: "Formato de la suite de pruebas"; openspec capability `suites`).

A suite file is YAML. Each case has a question and a list of assertions; a case passes only
when all its assertions pass. `schema/suite.v1.json` is generated from these models with
`python scripts/gen_schema.py`.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Annotated, Any, Literal

from pydantic import (
    AfterValidator,
    AwareDatetime,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    TypeAdapter,
    field_validator,
    model_validator,
)
from pydantic.json_schema import SkipJsonSchema

from fda_cli.normalization import label_key, normalize

Severity = Literal["critical", "major", "minor"]
Policy = Literal["all", "majority", "any"]

CASE_ID_PATTERN = r"^[a-z0-9]+(?:-[a-z0-9]+)*$"
SOURCE_PATTERN = r"^[a-z_\-]+:.+$"


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


# --------------------------------------------------------------------------- assertion params


Label = Annotated[str, Field(min_length=1, pattern=r"\S")]


def _timestamp(value: object) -> datetime:
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value)
        except ValueError:
            raise ValueError("expected an ISO 8601 timestamp with a time zone") from None
    if not isinstance(value, datetime) or value.tzinfo is None:
        raise ValueError("expected an ISO 8601 timestamp with a time zone")
    try:
        return value.astimezone(UTC)
    except OverflowError:
        raise ValueError("timestamp outside supported range") from None


Timestamp = Annotated[AwareDatetime, BeforeValidator(_timestamp)]


class NumericReference(StrictModel):
    model_config = ConfigDict(
        json_schema_extra={
            "if": {"properties": {"selection": {"const": "as_of"}}},
            "then": {"required": ["as_of"], "properties": {"as_of": {"type": "string"}}},
            "else": {"not": {"required": ["as_of"]}},
        }
    )
    source: Label
    selection: Literal["original", "latest", "as_of", "query"]
    as_of: Timestamp | None = None

    @model_validator(mode="after")
    def _cutoff(self) -> NumericReference:
        if self.selection == "as_of":
            if self.as_of is None:
                raise ValueError("selection as_of requires an as_of timestamp")
        elif "as_of" in self.model_fields_set:
            raise ValueError("as_of is only valid for selection as_of")
        return self


class NumericScope(StrictModel):
    model_config = ConfigDict(
        json_schema_extra={
            "anyOf": [{"required": [k]} for k in ("metric", "period", "unit", "filters")]
        }
    )
    metric: Label | None = None
    period: str | None = Field(
        default=None, pattern=r"^(?:Q[1-4] \d{4}|\d{4}(?:-(?:0[1-9]|1[0-2]))?)$"
    )
    unit: str | None = Field(default=None, pattern=r"^\S+$")
    filters: list[Label] | None = Field(
        default=None, min_length=1, json_schema_extra={"uniqueItems": True}
    )
    locale: Literal["es-ES", "en-US"] | None = None

    @model_validator(mode="after")
    def _qualifiers(self) -> NumericScope:
        if not any((self.metric, self.period, self.unit, self.filters)):
            raise ValueError("scope requires metric, period, unit or filters")
        if self.filters and len({s.strip().casefold() for s in self.filters}) != len(self.filters):
            raise ValueError("scope.filters must be distinct")
        return self


class NumericSpec(StrictModel):
    model_config = ConfigDict(
        json_schema_extra={
            "not": {"required": ["scope", "pick"]},
            "if": {"required": ["reference"]},
            "then": {
                "required": ["scope"],
                "properties": {
                    "reference": {"type": "object"},
                    "scope": {"type": "object"},
                    "value": {"type": "number"},
                },
            },
            "else": {"required": ["value"], "properties": {"value": {"type": "number"}}},
        }
    )
    value: float | None = None
    abs_tol: float | None = Field(default=None, ge=0)
    rel_tol: float | None = Field(default=None, ge=0)
    pick: Literal["any", "first"] = "any"
    scope: NumericScope | None = None
    reference: NumericReference | None = None

    @model_validator(mode="after")
    def _parameters(self) -> NumericSpec:
        if self.scope and "pick" in self.model_fields_set:
            raise ValueError("numeric.scope cannot be combined with pick")
        if "reference" in self.model_fields_set and not self.reference:
            raise ValueError("numeric.reference requires source and selection")
        if self.reference and not self.scope:
            raise ValueError("numeric.reference requires numeric.scope")
        if (
            self.reference
            and self.reference.selection == "query"
            and any(
                v is not None and not math.isfinite(v)
                for v in (self.value, self.abs_tol, self.rel_tol)
            )
        ):
            raise ValueError("dynamic reference values and tolerances must be finite")
        if self.value is None and (not self.reference or "value" in self.model_fields_set):
            raise ValueError("numeric requires a value unless a reference supplies it")
        return self


class AnalyticalSpec(StrictModel):
    """R42 checks have private evidence and require compatible evaluation hashes."""


def _label(text: str) -> str:
    if not label_key(text):
        raise ValueError("expected a non-blank label")
    return text


AnalyticalLabel = Annotated[Label, AfterValidator(_label)]
SetValues = Annotated[list[AnalyticalLabel], Field(json_schema_extra={"uniqueItems": True})]
RankingValues = Annotated[SetValues, Field(min_length=1)]
Number = Annotated[float, Field(strict=True, allow_inf_nan=False)]
Tolerance = Annotated[Number, Field(ge=0)]


class SetSpec(AnalyticalSpec):
    values: SetValues
    column: AnalyticalLabel | None = None

    @field_validator("values")
    @classmethod
    def _distinct(cls, values: list[str]) -> list[str]:
        if len({label_key(v) for v in values}) != len(values):
            raise ValueError("expected distinct labels")
        return values


class RankingSpec(SetSpec):
    values: RankingValues


class _Tolerances(AnalyticalSpec):
    abs_tol: Tolerance | None = None
    rel_tol: Tolerance | None = None


class TableCellSpec(_Tolerances):
    row: AnalyticalLabel
    column: AnalyticalLabel
    row_header: AnalyticalLabel | None = None
    value: Number
    unit: str | None = Field(default=None, pattern=r"^\S+$")
    locale: Literal["es-ES", "en-US"] | None = None

    @model_validator(mode="after")
    def _columns(self) -> TableCellSpec:
        if self.row_header and label_key(self.row_header) == label_key(self.column):
            raise ValueError("row_header and column must be distinct")
        return self


class NumericRangeSpec(AnalyticalSpec):
    min: Number
    max: Number
    scope: NumericScope | None = None

    @model_validator(mode="after")
    def _bounds(self) -> NumericRangeSpec:
        if self.min > self.max:
            raise ValueError("min must be less than or equal to max")
        return self


class PercentageChangeSpec(_Tolerances):
    model_config = ConfigDict(
        json_schema_extra={
            "if": {"required": ["value"]},
            "then": {
                "properties": {"value": {"type": "number"}, "from_value": False, "to_value": False},
            },
            "else": {
                "required": ["from_value", "to_value"],
                "properties": {"from_value": {"type": "number"}, "to_value": {"type": "number"}},
            },
        }
    )
    value: Number | None = None
    from_value: Annotated[Number, Field(gt=0)] | None = None
    to_value: Number | None = None
    scope: NumericScope | None = None

    @model_validator(mode="after")
    def _basis(self) -> PercentageChangeSpec:
        fields = self.model_fields_set & {"value", "from_value", "to_value"}
        if not (
            (fields == {"value"} and self.value is not None)
            or (
                fields == {"from_value", "to_value"}
                and self.from_value is not None
                and self.to_value is not None
            )
        ):
            raise ValueError("provide either value or both from_value and to_value")
        if self.scope and self.scope.unit not in (None, "%"):
            raise ValueError("percentage_change requires a percent unit")
        if not math.isfinite(self.expected):
            raise ValueError("percentage change outside supported range")
        return self

    @property
    def expected(self) -> float:
        if self.value is not None:
            return self.value
        assert self.from_value is not None and self.to_value is not None
        start, end = Decimal(str(self.from_value)), Decimal(str(self.to_value))
        return float(100 * (end - start) / start)


class DateIntervalSpec(AnalyticalSpec):
    start: date
    end: date

    @field_validator("start", "end", mode="before")
    @classmethod
    def _date(cls, v: object) -> date:
        if type(v) is date:
            return v
        if isinstance(v, str) and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", v):
            return date.fromisoformat(v)
        raise ValueError("expected an ISO date (YYYY-MM-DD)")

    @model_validator(mode="after")
    def _order(self) -> DateIntervalSpec:
        if self.start > self.end:
            raise ValueError("start must be on or before end")
        return self


class TextSpec(StrictModel):
    values: list[str] = Field(min_length=1)
    mode: Literal["all", "any"] = "all"
    case_sensitive: bool = False


def _query_fragment(text: str) -> str:
    if not normalize(text).strip():
        raise ValueError("expected a nonblank query fragment")
    return text


QueryFragment = Annotated[Label, Field(strict=True), AfterValidator(_query_fragment)]
QueryFragments = Annotated[list[QueryFragment], Field(strict=True, min_length=1)]
QueryLanguage = Literal["sql", "dax", "kql"]
_QUERY_LIST = TypeAdapter(QueryFragments)


class QuerySpec(StrictModel):
    values: QueryFragments
    mode: Literal["all", "any"] = "all"
    case_sensitive: bool = Field(default=False, strict=True)
    language: QueryLanguage | None = None

    @field_validator("language", mode="before", json_schema_input_type=QueryLanguage)
    @classmethod
    def _language(cls, value: object) -> object:
        if value is None:
            raise ValueError("omit language to check queries in any language")
        return value


class ForbiddenQuerySpec(QuerySpec):
    # Existing lists of forbidden fragments disallow even a single match.
    mode: Literal["all", "any"] = "any"


def _validate_regex(pattern: str) -> str:
    try:
        re.compile(pattern)
    except re.error as exc:
        position = f" at position {exc.pos}" if exc.pos is not None else ""
        raise ValueError(f"invalid regular expression{position}") from None
    except (OverflowError, RecursionError):
        raise ValueError("regular expression exceeds Python's size or nesting limits") from None
    return pattern


RegexPattern = Annotated[
    str, AfterValidator(_validate_regex), Field(description="A valid Python regular expression.")
]


class RegexSpec(StrictModel):
    pattern: RegexPattern


PLACEHOLDERS = ("{query}", "{expected_answer}", "{actual_answer}")


def validate_prompt(prompt: str) -> str:
    missing = [p for p in PLACEHOLDERS if p not in prompt]
    if missing:
        raise ValueError(f"judge prompt is missing placeholders: {', '.join(missing)}")
    return prompt


JudgePrompt = Annotated[
    str,
    AfterValidator(validate_prompt),
    Field(json_schema_extra={"allOf": [{"pattern": re.escape(p)} for p in PLACEHOLDERS]}),
]


class JudgeSpec(StrictModel):
    expected_answer: str
    prompt: JudgePrompt | None = None
    model: str | None = None


class ScoreSpec(StrictModel):
    threshold: float = Field(ge=0, le=1, strict=True, allow_inf_nan=False)

    @property
    def metric_id(self) -> str:
        raise NotImplementedError


class GEvalSpec(ScoreSpec):
    rubric: Literal["correctness", "completeness"]

    @property
    def metric_id(self) -> str:
        return f"geval.{self.rubric}"


class FactualSpec(ScoreSpec):
    mode: Literal["precision", "recall", "f1"] = "f1"

    @property
    def metric_id(self) -> str:
        return f"factual_correctness.{self.mode}"


def _text_shorthand(value: Any) -> Any:
    """`contains: ["a", "b"]` or `contains: "a"` -> `{values: [...]}`."""
    if isinstance(value, str):
        return {"values": [value]}
    if isinstance(value, list):
        return {"values": value}
    return value


def _query_shorthand(value: Any) -> Any:
    if isinstance(value, list):
        # Keep shorthand validation locations at the original YAML item index.
        return {"values": _QUERY_LIST.validate_python(value)}
    if isinstance(value, dict) and value.keys() - QuerySpec.model_fields.keys():
        # A fragment with an unquoted colon can become a YAML key. Never echo it.
        raise ValueError("unknown query check field, use values, mode, case_sensitive or language")
    if value is None:
        raise ValueError("expected query fragments or an object with values")
    return _text_shorthand(value)


ASSERTION_KINDS = (
    "numeric",
    "ranking",
    "set",
    "table_cell",
    "numeric_range",
    "percentage_change",
    "date_interval",
    "contains",
    "not_contains",
    "regex",
    "refusal",
    "max_latency_s",
    "llm_judge",
    "geval",
    "factual_correctness",
    "query_contains",
    "query_not_contains",
)

AssertionKind = Literal[
    "numeric",
    "ranking",
    "set",
    "table_cell",
    "numeric_range",
    "percentage_change",
    "date_interval",
    "contains",
    "not_contains",
    "regex",
    "refusal",
    "max_latency_s",
    "llm_judge",
    "geval",
    "factual_correctness",
    "query_contains",
    "query_not_contains",
]


class AssertionSpec(StrictModel):
    """One assertion: a mapping with exactly one key, e.g. `- numeric: {value: 10}`."""

    model_config = ConfigDict(
        extra="forbid",
        frozen=True,
        json_schema_extra={"minProperties": 1, "maxProperties": 1},
    )

    numeric: NumericSpec | None = None
    ranking: RankingSpec | None = None
    set: SetSpec | None = None
    table_cell: TableCellSpec | SkipJsonSchema[None] = None
    numeric_range: NumericRangeSpec | SkipJsonSchema[None] = None
    percentage_change: PercentageChangeSpec | SkipJsonSchema[None] = None
    date_interval: DateIntervalSpec | SkipJsonSchema[None] = None
    contains: TextSpec | None = None
    not_contains: TextSpec | None = None
    regex: RegexSpec | None = None
    refusal: bool | None = None
    max_latency_s: float | None = Field(default=None, gt=0)
    llm_judge: JudgeSpec | None = None
    geval: GEvalSpec | None = None
    factual_correctness: FactualSpec | None = None
    query_contains: QuerySpec | None = None
    query_not_contains: ForbiddenQuerySpec | None = None

    @field_validator("ranking", mode="before", json_schema_input_type=RankingSpec | RankingValues)
    @classmethod
    def _ranking_shorthand(cls, v: Any) -> Any:
        return {"values": v} if isinstance(v, list) else v

    @field_validator("set", mode="before", json_schema_input_type=SetSpec | SetValues)
    @classmethod
    def _set_shorthand(cls, v: Any) -> Any:
        return {"values": v} if isinstance(v, list) else v

    @field_validator("numeric", mode="before", json_schema_input_type=NumericSpec | float)
    @classmethod
    def _numeric_shorthand(cls, v: Any) -> Any:
        if isinstance(v, int | float) and not isinstance(v, bool):
            return {"value": v}
        return v

    @field_validator(
        "contains",
        "not_contains",
        mode="before",
        json_schema_input_type=TextSpec | str | Annotated[list[str], Field(min_length=1)],
    )
    @classmethod
    def _text_shorthand(cls, v: Any) -> Any:
        return _text_shorthand(v)

    @field_validator(
        "query_contains",
        mode="before",
        json_schema_input_type=QuerySpec | QueryFragment | QueryFragments,
    )
    @classmethod
    def _required_query(cls, v: Any) -> Any:
        return _query_shorthand(v)

    @field_validator(
        "query_not_contains",
        mode="before",
        json_schema_input_type=ForbiddenQuerySpec | QueryFragment | QueryFragments,
    )
    @classmethod
    def _forbidden_query(cls, v: Any) -> Any:
        return _query_shorthand(v)

    @field_validator("regex", mode="before", json_schema_input_type=RegexSpec | RegexPattern)
    @classmethod
    def _regex_shorthand(cls, v: Any) -> Any:
        return {"pattern": v} if isinstance(v, str) else v

    @model_validator(mode="after")
    def _exactly_one(self) -> AssertionSpec:
        keys = self.model_fields_set
        if len(keys) != 1 or getattr(self, next(iter(keys))) is None:
            raise ValueError(
                f"an assertion must have exactly one key with a value, got {sorted(keys)}"
            )
        return self

    @property
    def kind(self) -> AssertionKind:
        for k in ASSERTION_KINDS:
            if getattr(self, k) is not None:
                return k  # type: ignore[return-value]
        raise AssertionError("unreachable: validated in _exactly_one")

    @property
    def params(self) -> Any:
        return getattr(self, self.kind)


# --------------------------------------------------------------------------- cases and suites


LanguageTag = Annotated[
    str, Field(pattern=r"^[A-Za-z]{2,3}(?:-[A-Za-z]{4})?(?:-(?:[A-Za-z]{2}|[0-9]{3}))?$")
]
UserQuestion = Annotated[Label, Field(strict=True)]


class ConsistencySpec(StrictModel):
    """The author confirms that the questions in this group have equivalent intent."""

    group: str = Field(pattern=CASE_ID_PATTERN)
    language: LanguageTag


class Case(StrictModel):
    model_config = ConfigDict(
        json_schema_extra={
            "if": {
                "properties": {
                    "expect": {
                        "contains": {
                            "anyOf": [
                                {"required": ["geval"]},
                                {"required": ["factual_correctness"]},
                            ]
                        }
                    }
                }
            },
            "then": {
                "required": ["expected_answer"],
                "properties": {"expected_answer": {"type": "string"}},
            },
        }
    )
    id: str = Field(pattern=CASE_ID_PATTERN, description="Stable id; baseline key. Never rename.")
    question: UserQuestion
    expect: list[AssertionSpec] = Field(min_length=1)
    consistency: ConsistencySpec | SkipJsonSchema[None] = None
    expected_answer: Label | None = None
    severity: Severity | None = None
    tags: list[str] = Field(default_factory=list)
    repeat: int | None = Field(default=None, ge=1, le=10)
    policy: Policy | None = None
    source: str | None = Field(
        default=None,
        pattern=SOURCE_PATTERN,
        description="Data source expected to answer, e.g. lakehouse_tables:sales_lh",
    )
    reference_query: str | None = None
    turns: list[UserQuestion] = Field(
        default_factory=list,
        strict=True,
        description="Previous user questions to ask in order before evaluating the final question.",
    )

    @field_validator("consistency")
    @classmethod
    def _consistency(cls, value: ConsistencySpec | None) -> ConsistencySpec:
        if value is None:
            raise ValueError("consistency requires group and language")
        return value

    @model_validator(mode="after")
    def _scores(self) -> Case:
        scores = [a.params.metric_id for a in self.expect if isinstance(a.params, ScoreSpec)]
        if scores and not self.expected_answer:
            raise ValueError("expected_answer is required for scored assertions")
        if len(set(scores)) != len(scores):
            raise ValueError("expect contains duplicate rubric or mode")
        return self


class Defaults(StrictModel):
    severity: Severity = "major"
    repeat: int = Field(default=1, ge=1, le=10)
    policy: Policy = "majority"
    tags: list[str] = Field(default_factory=list)


class Suite(StrictModel):
    version: Literal[1]
    agent: str = Field(min_length=1, description="Agent key defined in fda-cli.yaml")
    defaults: Defaults = Field(default_factory=Defaults)
    cases: list[Case] = Field(min_length=1)


@dataclass(frozen=True)
class ResolvedCase:
    """A case with the suite defaults applied, ready to run."""

    id: str
    agent: str
    question: str
    expect: tuple[AssertionSpec, ...]
    severity: Severity
    tags: tuple[str, ...]
    repeat: int
    policy: Policy
    source: str | None
    reference_query: str | None
    turns: tuple[str, ...]
    suite_file: str
    expected_answer: str | None = None
    consistency: ConsistencySpec | None = None

    @property
    def questions(self) -> tuple[str, ...]:
        """All user questions in a single attempt, in execution order."""
        return (*self.turns, self.question)

    @property
    def needs_judge(self) -> bool:
        return any(a.kind == "llm_judge" or isinstance(a.params, ScoreSpec) for a in self.expect)


def resolve(suite: Suite, suite_file: str) -> list[ResolvedCase]:
    d = suite.defaults
    return [
        ResolvedCase(
            id=c.id,
            agent=suite.agent,
            question=c.question,
            expect=tuple(c.expect),
            severity=c.severity or d.severity,
            tags=tuple(dict.fromkeys([*d.tags, *c.tags])),
            repeat=c.repeat or d.repeat,
            policy=c.policy or d.policy,
            source=c.source,
            reference_query=c.reference_query,
            turns=tuple(c.turns),
            suite_file=suite_file,
            expected_answer=c.expected_answer,
            consistency=c.consistency,
        )
        for c in suite.cases
    ]
