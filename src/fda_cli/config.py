"""`fda-cli.yaml`: agents, environments, judge, run limits, gate and baseline settings.

Expand `${NAME}` in configuration values. Fabric authentication and the optional judge
credential are resolved independently at run time.
"""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, StrictBool, ValidationError, model_validator
from ruamel.yaml import YAML
from ruamel.yaml.error import YAMLError

ENV_PATTERN = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}")
MCP_URL_TEMPLATE = (
    "https://api.fabric.microsoft.com/v1/mcp/workspaces/{workspace_id}"
    "/dataagents/{data_agent_id}/agent"
)
DEFAULT_CONFIG_FILE = "fda-cli.yaml"


class ConfigError(Exception):
    pass


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Environment(_Model):
    workspace_id: str
    data_agent_id: str
    mcp_url: str | None = Field(default=None, description="Override of the MCP endpoint URL")

    @property
    def endpoint(self) -> str:
        return self.mcp_url or MCP_URL_TEMPLATE.format(
            workspace_id=self.workspace_id, data_agent_id=self.data_agent_id
        )

    def unresolved(self) -> list[str]:
        return [
            name
            for name, value in self.model_dump().items()
            if isinstance(value, str) and (not value.strip() or ENV_PATTERN.search(value))
        ]


class AgentConfig(_Model):
    suites: str
    environments: dict[str, Environment]


class AuthConfig(_Model):
    method: Literal["default", "cli", "service_principal"] = "default"


class JudgeConfig(_Model):
    endpoint: str | None = None
    model: str | None = None
    protocol: Literal["auto", "chat_completions", "responses", "ollama"] = "auto"
    api_key_env: str | None = Field(default=None, pattern=r"^[A-Za-z_][A-Za-z0-9_]*$")
    temperature: float | None = Field(default=0.0, allow_inf_nan=False)
    json_mode: bool = False
    prompt_file: str | None = None

    @model_validator(mode="before")
    @classmethod
    def resolve_protocol(cls, data: Any) -> Any:
        """Resolve defaults once so the client, calibration and judge hash agree."""
        if not isinstance(data, dict):
            return data
        values = data.copy()
        if values.get("protocol", "auto") == "auto":
            endpoint = values.get("endpoint")
            try:
                path = urlsplit(endpoint).path.rstrip("/") if isinstance(endpoint, str) else ""
            except ValueError:
                # The transport validates URLs only when a judge is actually needed.
                path = ""
            if path.endswith("/responses"):
                values["protocol"] = "responses"
            elif path.endswith("/api/chat"):
                values["protocol"] = "ollama"
            else:
                values["protocol"] = "chat_completions"
        if values["protocol"] == "responses":
            values.setdefault("temperature", None)
        return values

    @property
    def configured(self) -> bool:
        return all(
            value and value.strip() and "${" not in value for value in (self.endpoint, self.model)
        )


class RunConfig(_Model):
    concurrency: int = Field(default=2, ge=1, le=16)
    max_questions: int = Field(default=200, ge=1)
    timeout_s: float = Field(default=120, gt=0)
    retries: int = Field(default=3, ge=0, le=10)


class GateConfig(_Model):
    fail_on_critical: bool = True
    fail_on_unstable_critical: bool = False
    fail_on_inconsistent: StrictBool = False
    fail_on_missing_query: StrictBool = False
    max_drop_pp: float | None = Field(default=3.0, ge=0)
    max_new_failures: int | None = Field(default=0, ge=0)
    max_p95_latency_s: float | None = Field(default=None, ge=0, strict=True, allow_inf_nan=False)
    max_latency_regression_pct: float | None = Field(
        default=None, ge=0, strict=True, allow_inf_nan=False
    )


class BaselineConfig(_Model):
    # Keep legacy labels readable. The CLI itself always reads and writes local files.
    store: Literal["artifact", "git", "file"] = "file"
    path: str = ".fda-cli/baselines"


class ReportConfig(_Model):
    comment_details: bool = False


class Config(_Model):
    version: Literal[1]
    agents: dict[str, AgentConfig]
    auth: AuthConfig = Field(default_factory=AuthConfig)
    judge: JudgeConfig = Field(default_factory=JudgeConfig)
    run: RunConfig = Field(default_factory=RunConfig)
    gate: GateConfig = Field(default_factory=GateConfig)
    baseline: BaselineConfig = Field(default_factory=BaselineConfig)
    report: ReportConfig = Field(default_factory=ReportConfig)

    def environment(self, agent: str, env: str) -> Environment:
        if agent not in self.agents:
            raise ConfigError(f"agent '{agent}' is not defined in the configuration")
        envs = self.agents[agent].environments
        if env not in envs:
            raise ConfigError(f"environment '{env}' is not defined for agent '{agent}'")
        environment = envs[env]
        missing = environment.unresolved()
        if missing:
            raise ConfigError(
                f"missing or unresolved settings in {agent}.{env}: {', '.join(missing)}. "
                "Check the environment variables or uncomment them in the file supplied "
                "with --env-file."
            )
        try:
            url = urlsplit(environment.endpoint)
            valid = url.scheme in {"http", "https"} and url.hostname and url.username is None
            _ = url.port
        except ValueError:
            valid = False
        if not valid or any(ch.isspace() for ch in environment.endpoint):
            raise ConfigError(f"invalid MCP endpoint in {agent}.{env}. Check the URL and IDs.")
        return environment


def expand_env(value: Any) -> Any:
    if isinstance(value, str):
        return ENV_PATTERN.sub(lambda m: os.environ.get(m.group(1), m.group(0)), value)
    if isinstance(value, dict):
        return {k: expand_env(v) for k, v in value.items()}
    if isinstance(value, list):
        return [expand_env(v) for v in value]
    return value


def load_config(path: Path) -> Config:
    if not path.exists():
        raise ConfigError(f"configuration file not found: {path}")
    try:
        raw = YAML(typ="safe").load(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError) as exc:
        raise ConfigError(f"{path}: cannot read UTF-8 configuration") from exc
    except YAMLError as exc:
        line = getattr(getattr(exc, "problem_mark", None), "line", None)
        where = f"{path}:{line + 1}" if line is not None else str(path)
        raise ConfigError(
            f"{where}: invalid configuration YAML. Check indentation and syntax."
        ) from None
    judge = raw.get("judge") if isinstance(raw, dict) else None
    if isinstance(judge, dict) and "${" in str(judge.get("api_key_env")):
        raise ConfigError("judge.api_key_env must name a variable, without ${...}")
    try:
        return Config.model_validate(expand_env(raw))
    except ValidationError as exc:
        lines = [f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in exc.errors()]
        raise ConfigError(f"{path}: invalid configuration\n  " + "\n  ".join(lines)) from exc
