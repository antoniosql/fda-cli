"""Private, local input for the paired benchmark preparation pilot (R41)."""

from __future__ import annotations

import math
import stat
import warnings
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Any, Literal, TypeVar

from pydantic import Field, ValidationError, field_validator, model_validator
from ruamel.yaml import YAML
from ruamel.yaml.error import YAMLError, YAMLWarning

from fda_cli.config import ConfigError
from fda_cli.references import scope_key
from fda_cli.suite.benchmark import Material, Request
from fda_cli.suite.loader import _line_of, load_suites
from fda_cli.suite.models import CASE_ID_PATTERN, Label, ResolvedCase, StrictModel

Group = Literal["a", "b"]
Method = Literal["manual", "assisted"]
OWNER_PHASES = ("preparation", "drafting", "verification", "corrections")
PHASES = (*OWNER_PHASES, "model_wait", "engineering")
_Duration = Annotated[float, Field(strict=True, ge=0, allow_inf_nan=False)]
_RequestId = Annotated[str, Field(pattern=CASE_ID_PATTERN)]


class Minutes(StrictModel):
    preparation: _Duration
    drafting: _Duration
    verification: _Duration
    corrections: _Duration
    model_wait: _Duration = 0
    engineering: _Duration = 0

    @property
    def owner_minutes(self) -> float:
        return self.preparation + self.drafting + self.verification + self.corrections

    @model_validator(mode="after")
    def _active(self) -> Minutes:
        if not math.isfinite(self.owner_minutes) or self.owner_minutes <= 0:
            raise ValueError("owner minutes must have a positive finite total")
        return self


class Session(StrictModel):
    group: Group
    minutes: Minutes | Label
    suite: Label | None = None


class Reviewer(StrictModel):
    id: Label
    manual: Session
    assisted: Session

    @model_validator(mode="after")
    def _opposite_groups(self) -> Reviewer:
        if self.manual.group == self.assisted.group:
            raise ValueError("manual and assisted sessions require opposite groups")
        return self


class Pair(StrictModel):
    a: _RequestId
    b: _RequestId


class PilotPlan(StrictModel):
    version: Literal[1]
    sample: Literal["synthetic", "observed"]
    material: Label
    pairs: list[Pair] = Field(min_length=1)
    reviewers: list[Reviewer] = Field(min_length=1)

    @field_validator("version", mode="before")
    @classmethod
    def _version(cls, value: object) -> object:
        if type(value) is not int:
            raise ValueError("version must be an integer")
        return value

    @field_validator("reviewers")
    @classmethod
    def _unique_reviewers(cls, reviewers: list[Reviewer]) -> list[Reviewer]:
        if len({r.id.strip().casefold() for r in reviewers}) != len(reviewers):
            raise ValueError("duplicate reviewer")
        return reviewers


@dataclass(frozen=True)
class LoadedSession:
    method: Method
    group: Group
    minutes: Minutes
    cases: list[ResolvedCase]


@dataclass(frozen=True)
class LoadedPilot:
    plan: PilotPlan
    material: Material
    sessions: list[LoadedSession]


_T = TypeVar("_T", bound=StrictModel)


def _read(path: Path, model: type[_T], where: str) -> tuple[_T, Any]:
    """Use plan field locations instead of private paths, labels or arbitrary YAML keys."""
    try:
        raw = YAML(typ="rt").load(path.read_text(encoding="utf-8-sig"))
        return model.model_validate(raw), raw
    except ValidationError as exc:
        error = exc.errors(include_input=False)[0]
        loc = list(error["loc"])
        if loc[3:5] == ["minutes", "Minutes"]:
            del loc[4]  # The union branch is not a YAML key.
        line = _line_of(raw, loc) or 1
        field = str(loc[0]) if loc and loc[0] in model.model_fields else model.__name__
        reason = "unknown field" if error["type"] == "extra_forbidden" else f"invalid {field}"
        if error["type"] == "value_error" and model in (PilotPlan, Minutes):
            reason = error["msg"].removeprefix("Value error, ")
        raise ConfigError(f"{where}:{line}: {reason}") from None
    except (OSError, YAMLError, ValueError, OverflowError, RecursionError) as exc:
        line = getattr(getattr(exc, "problem_mark", None), "line", 0) + 1
        raise ConfigError(f"{where}:{line}: cannot read UTF-8 YAML") from None


def _profile(request: Request) -> tuple[object, ...]:
    scope = request.scope
    period = scope.period
    granularity = None
    if period:
        granularity = "quarter" if period.startswith("Q") else "month" if "-" in period else "year"
    return scope.metric, scope.unit, granularity, len(scope.filters or ()), request.revision


def _groups(plan: PilotPlan, raw: Any, material: Material) -> dict[str, set[str]]:
    requests = {r.id: r for r in material.requests}
    scopes = {(scope_key(r.scope), r.revision) for r in material.requests}
    if len(scopes) != len(requests):
        raise ConfigError("material: requests must identify distinct scopes or revisions")
    groups: dict[str, set[str]] = {"a": set(), "b": set()}
    for i, pair in enumerate(plan.pairs):
        where = f"pilot plan:{_line_of(raw, ['pairs', i]) or 1}"
        for group, key in (("a", pair.a), ("b", pair.b)):
            if key not in requests or key in groups["a"] or key in groups["b"]:
                raise ConfigError(f"{where}: unknown or repeated request in pairs")
            groups[group].update((key, key + "-alt"))
        if _profile(requests[pair.a]) != _profile(requests[pair.b]):
            raise ConfigError(f"{where}: incompatible requests in pair")
    if len(plan.pairs) * 2 != len(requests):
        raise ConfigError("pilot plan: assign every control request to exactly one pair")
    return groups


def _file(path: Path, where: str, seen: set[tuple[int, int]]) -> Path:
    try:
        info = path.stat()
    except (OSError, ValueError, OverflowError):
        raise ConfigError(f"{where}: cannot access file") from None
    if not stat.S_ISREG(info.st_mode):
        raise ConfigError(f"{where}: expected a regular file")
    # Compare physical files so aliases and hard links cannot duplicate a session.
    key = info.st_dev, info.st_ino
    if key in seen:
        raise ConfigError(f"{where}: each session requires separate input files")
    seen.add(key)
    return path


def _cases(path: Path, where: str, agent: str, assigned: set[str]) -> list[ResolvedCase]:
    try:
        # A boolean or a quoted number must never count as a checked amount.
        loaded = load_suites([path], strict=True)
    except (OSError, ValueError, OverflowError, RecursionError):
        raise ConfigError(f"{where}: invalid suite") from None
    if loaded.problems:
        raise ConfigError(f"{where}:{loaded.problems[0].line or 1}: invalid suite")
    for i, case in enumerate(loaded.cases):
        if case.agent != agent:
            raise ConfigError(f"{where}: agent does not match the control")
        if case.id not in assigned:
            raise ConfigError(f"{where}: cases.{i} is not assigned to this group")
    return loaded.cases


def load_pilot(path: Path) -> LoadedPilot:
    # ruamel warnings can include complete source lines. Invalid explicit YAML
    # tags and version directives can also raise ordinary Python exceptions.
    with warnings.catch_warnings():
        warnings.simplefilter("error", YAMLWarning)
        try:
            return _load_pilot(path)
        except (YAMLWarning, LookupError, AttributeError, AssertionError, TypeError):
            raise ConfigError("invalid YAML in pilot inputs") from None


def _load_pilot(path: Path) -> LoadedPilot:
    seen: set[tuple[int, int]] = set()
    plan, raw = _read(path, PilotPlan, "pilot plan")
    control = _file(path.parent / plan.material, "material", seen)
    material, _ = _read(control, Material, "material")
    groups = _groups(plan, raw, material)
    sessions: list[LoadedSession] = []
    for index, reviewer in enumerate(plan.reviewers):
        assignments: dict[Method, Session] = {
            "manual": reviewer.manual,
            "assisted": reviewer.assisted,
        }
        for method, session in assignments.items():
            where = f"reviewers.{index}.{method}"
            minutes = session.minutes
            if isinstance(minutes, str):
                source = _file(path.parent / minutes, f"{where}.minutes", seen)
                minutes, _ = _read(source, Minutes, f"{where}.minutes")
            cases = []
            if session.suite is not None:
                source = _file(path.parent / session.suite, f"{where}.suite", seen)
                cases = _cases(source, f"{where}.suite", material.agent, groups[session.group])
            sessions.append(LoadedSession(method, session.group, minutes, cases))
    return LoadedPilot(plan, material, sessions)
