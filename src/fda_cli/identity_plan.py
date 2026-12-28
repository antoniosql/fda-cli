"""Offline validation for reviewed identity and row visibility comparisons (R45)."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field, ValidationError, ValidationInfo, field_validator
from ruamel.yaml import YAML
from ruamel.yaml.error import YAMLError

from fda_cli.config import Config, ConfigError
from fda_cli.fabric.read_only import validate_row_count
from fda_cli.query_catalog import Name, Query
from fda_cli.suite.loader import _line_of, load_suites
from fda_cli.suite.models import CASE_ID_PATTERN, ResolvedCase, StrictModel

_Key = Annotated[str, Field(pattern=CASE_ID_PATTERN)]
_Variable = Annotated[str, Field(pattern=r"^[A-Z_][A-Z0-9_]*$")]


class CliAuth(StrictModel):
    method: Literal["cli"]
    config_dir_env: _Variable


class ServicePrincipalAuth(StrictModel):
    method: Literal["service_principal"]
    prefix: _Variable


ProfileAuth = Annotated[CliAuth | ServicePrincipalAuth, Field(discriminator="method")]


class Profile(StrictModel):
    agent: Name
    visibility: Name
    visible_rows: int = Field(strict=True, ge=0)
    auth: ProfileAuth


class IdentityPlan(StrictModel):
    version: Literal[1]
    environment: Name
    snapshot: Name
    cases: list[_Key] = Field(min_length=1)
    profiles: dict[_Key, Profile] = Field(min_length=2)
    control: Query

    @field_validator("version", mode="before")
    @classmethod
    def _version(cls, value: object) -> object:
        if type(value) is not int:
            raise ValueError("version must be an integer")
        return value

    @field_validator("cases")
    @classmethod
    def _unique_cases(cls, cases: list[str]) -> list[str]:
        if len(set(cases)) != len(cases):
            raise ValueError("duplicate case IDs")
        return cases

    @field_validator("profiles")
    @classmethod
    def _profiles(cls, profiles: dict[str, Profile]) -> dict[str, Profile]:
        if len({profile.auth for profile in profiles.values()}) != len(profiles):
            raise ValueError("duplicate credential settings")
        counts: dict[str, int] = {}
        for profile in profiles.values():
            if counts.setdefault(profile.visibility, profile.visible_rows) != profile.visible_rows:
                raise ValueError("inconsistent counts for one visibility")
        return profiles

    @field_validator("control")
    @classmethod
    def _control(cls, control: Query, info: ValidationInfo) -> Query:
        validate_row_count(control.language, control.query)
        if control.scope.filters or control.scope.period:
            raise ValueError("the control must cover all rows")
        if control.language == "dax" and any(
            p.auth.method == "service_principal" for p in info.data.get("profiles", {}).values()
        ):
            raise ValueError("DAX RLS controls require signed-in users")
        return control


def load_plan(path: Path) -> IdentityPlan:
    """Keep unknown keys, account labels, source settings and YAML snippets private."""
    try:
        raw = YAML(typ="rt").load(path.read_text(encoding="utf-8"))
        return IdentityPlan.model_validate(raw)
    except ValidationError as exc:
        error = exc.errors(include_input=False)[0]
        # Discriminators are not YAML path elements.
        loc = list(error["loc"])
        if loc[:1] == ["control"] and len(loc) > 1:
            del loc[1]
        if loc[:1] == ["profiles"] and len(loc) > 3 and loc[2] == "auth":
            del loc[3]
        field = str(loc[0]) if loc and loc[0] in IdentityPlan.model_fields else "plan"
        line = _line_of(raw, loc) or 1
        reason = "unknown field" if error["type"] == "extra_forbidden" else f"invalid {field}"
        if len(loc) == 1 and error["type"] == "value_error":
            # Only these plan validators use static messages with no input values.
            reason = error["msg"].removeprefix("Value error, ")
        raise ConfigError(f"identity plan line {line}: {reason}") from None
    except (OSError, YAMLError, ValueError, OverflowError, RecursionError):
        raise ConfigError(
            "cannot read identity plan. Check UTF-8 YAML and duplicate keys."
        ) from None


def _validate_case(case: ResolvedCase, where: str) -> None:
    if not case.question.strip() or case.turns:
        raise ConfigError(f"{where} requires a single nonblank question")
    content = False
    if case.needs_judge or any(check.kind.startswith("query_") for check in case.expect):
        raise ConfigError(f"{where} requires deterministic answer checks")
    for check in case.expect:
        spec = check.numeric
        if spec and (
            spec.reference
            or any(
                v is not None and not math.isfinite(v)
                for v in (spec.value, spec.abs_tol, spec.rel_tol)
            )
        ):
            raise ConfigError(f"{where} requires fixed finite numeric expectations")
        text = check.contains or check.not_contains
        if (text and any(not value.strip() for value in text.values)) or (
            check.regex and not check.regex.pattern.strip()
        ):
            raise ConfigError(f"{where} requires nonblank text checks")
        if check.kind not in {"max_latency_s", "not_contains"} and check.refusal is not False:
            content = True
    if not content:
        raise ConfigError(f"{where} requires a positive answer check or an expected refusal")


def bind_plan(plan: IdentityPlan, cfg: Config, config_path: Path) -> dict[str, list[ResolvedCase]]:
    """Resolve the same case IDs in plan order, retaining each profile's own expectations."""
    bound: dict[str, list[ResolvedCase]] = {}
    questions: dict[str, str] = {}
    target = None
    for position, (key, profile) in enumerate(plan.profiles.items(), 1):
        where = f"profile {position}"
        agent = cfg.agents.get(profile.agent)
        if not agent or plan.environment not in agent.environments:
            raise ConfigError(f"{where} requires a configured agent and environment")
        env = agent.environments[plan.environment]
        # Offline validation accepts the same unresolved placeholders in all profiles.
        current = (env.workspace_id, env.data_agent_id, env.endpoint)
        if any(not value.strip() for value in current) or (target and target != current):
            raise ConfigError(f"{where} must use the same workspace, item and endpoint")
        if not env.unresolved():
            try:
                cfg.environment(profile.agent, plan.environment)
            except ConfigError:
                raise ConfigError(f"{where} has an invalid endpoint") from None
        target = current
        loaded = load_suites([config_path.parent / agent.suites], agent=profile.agent)
        if not loaded.ok:
            raise ConfigError(f"{where} has invalid suites. Run validate on the suite files.")
        cases = {case.id: case for case in loaded.cases}
        bound[key] = []
        for case_id in plan.cases:
            case = cases.get(case_id)
            if case is None:
                raise ConfigError(f"{where} is missing case {case_id}")
            _validate_case(case, f"{where} case {case_id}")
            if questions.setdefault(case_id, case.question) != case.question:
                raise ConfigError(f"{where} case {case_id} has a different question")
            bound[key].append(case)
    return bound
