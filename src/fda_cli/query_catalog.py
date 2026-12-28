"""Operator-supplied catalog of independent, scoped reference reads (R43)."""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import AfterValidator, Field, ValidationError, ValidationInfo, field_validator
from ruamel.yaml import YAML
from ruamel.yaml.error import YAMLError

from fda_cli.config import Config, ConfigError
from fda_cli.fabric.read_only import validate_statement
from fda_cli.metrics import fingerprint
from fda_cli.references import Evidence, Selections, query_checks, scope_key, scope_labels
from fda_cli.suite.loader import _line_of
from fda_cli.suite.models import Label, NumericScope, ResolvedCase, StrictModel


def _literal(value: str) -> str:
    if "${" in value or not value.isprintable() or value != value.strip():
        raise ValueError("use a literal label without interpolation or surrounding whitespace")
    return value


Name = Annotated[Label, AfterValidator(_literal)]
Database = Annotated[Name, Field(max_length=128, pattern=r"^[^;{}]+$")]
ResourceID = Annotated[str, Field(pattern=r"(?i)^[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}$")]
# A catalog can select an item, never a URL, port, ODBC connection string or token audience.
_HOST = r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?"


class _Query(StrictModel):
    language: str
    scope: NumericScope
    query: Label = Field(max_length=16384, repr=False)

    @field_validator("query")
    @classmethod
    def _read_only(cls, value: str, info: ValidationInfo) -> str:
        if language := info.data.get("language"):
            validate_statement(language, value)
        return value

    @field_validator("scope")
    @classmethod
    def _scope(cls, scope: NumericScope) -> NumericScope:
        for label in [scope.metric, scope.unit, *(scope.filters or [])]:
            if label:
                _literal(label)
        return scope


class SQLQuery(_Query):
    language: Literal["sql"]
    server: str = Field(pattern=_HOST + r"\.(?:datawarehouse|database)\.fabric\.microsoft\.com$")
    database: Database


class DAXQuery(_Query):
    language: Literal["dax"]
    workspace_id: ResourceID
    dataset_id: ResourceID


class KQLQuery(_Query):
    language: Literal["kql"]
    server: str = Field(pattern=_HOST + r"\.z[0-9]+\.kusto\.fabric\.microsoft\.com$")
    database: Database


Query = Annotated[SQLQuery | DAXQuery | KQLQuery, Field(discriminator="language")]


class QueryCatalog(StrictModel):
    version: Literal[1]
    agent: Name
    environment: Name
    identity: Name
    visibility: Name
    snapshot: Name | None = None
    timeout_s: int = Field(default=30, strict=True, ge=1, le=120)
    queries: dict[Name, Query] = Field(min_length=1)

    @field_validator("version", mode="before")
    @classmethod
    def _version(cls, value: object) -> object:
        if type(value) is not int:
            raise ValueError("version must be an integer")
        return value


def load_catalog(path: Path) -> QueryCatalog:
    """Validate all entries before authentication. Keep the catalog out of diagnostics."""
    try:
        raw = YAML(typ="rt").load(path.read_text(encoding="utf-8"))
        return QueryCatalog.model_validate(raw)
    except ValidationError as exc:
        messages = []
        for error in exc.errors(include_input=False):
            loc = list(error["loc"])
            if loc[:1] == ["queries"] and len(loc) > 2 and loc[2] in ("sql", "dax", "kql"):
                del loc[2]  # The discriminated union adds a language outside the YAML path.
            line = _line_of(raw, loc) or 1
            if len(loc) > 1 and loc[0] == "queries":
                loc[1] = "*"
            if error["type"] == "extra_forbidden":
                loc[-1] = "unknown_field"
            field = ".".join(map(str, loc)) or "catalog"
            reason = error["type"]
            if field == "queries.*.query" and reason == "value_error":
                reason = "expected one supported read-only statement"
            messages.append(f"{path}:{line}: invalid {field} ({reason})")
        raise ConfigError("\n".join(messages)) from None
    except (OSError, YAMLError, ValueError, OverflowError, RecursionError):
        raise ConfigError(f"{path}: cannot read reference queries. Check UTF-8 YAML.") from None


def bind_catalog(
    path: Path | None, cases: Sequence[ResolvedCase], cfg: Config | None, env: str | None = None
) -> QueryCatalog | None:
    """Bind the suite and requested environment to an explicitly supplied catalog."""
    catalog = load_catalog(path) if path else None
    if catalog and cfg:
        agent = cfg.agents.get(catalog.agent)
        if not agent or catalog.environment not in agent.environments:
            raise ConfigError(f"{path}: unknown reference catalog agent or environment")
    if catalog and env is not None and catalog.environment != env:
        raise ConfigError(f"{path}: reference catalog environment differs from --env")
    for case in cases:
        for ref, scope in query_checks(case):
            where = f"{case.suite_file} [{case.id}] numeric.reference"
            if not catalog:
                raise ConfigError(f"{where} requires --reference-queries FILE")
            if catalog.agent != case.agent:
                raise ConfigError(f"{where} has a different agent from the catalog")
            entry = catalog.queries.get(ref.source)
            if not entry:
                raise ConfigError(f"{where}.source is missing from the catalog")
            if scope_key(scope) != scope_key(entry.scope):
                raise ConfigError(f"{where} scope differs from the catalog")
    return catalog


def read_query(query: Query, credential: Any, timeout_s: int) -> Decimal:
    """Dispatch an operator-reviewed scalar read with the supplied identity."""
    from fda_cli.fabric.rest_references import read_dax, read_kql
    from fda_cli.fabric.sql_reference import read_sql

    if isinstance(query, SQLQuery):
        return read_sql(query, credential, timeout_s)
    if isinstance(query, DAXQuery):
        return read_dax(query, credential, timeout_s)
    return read_kql(query, credential, timeout_s)


def read_queries(
    catalog: QueryCatalog, cases: Iterable[ResolvedCase], credential: Any
) -> Selections:
    """Freeze each bound reference before opening the MCP session or output files."""
    observations: Selections = {}
    for case in cases:
        for ref, scope in query_checks(case):
            key = ref, scope_key(scope)
            if key in observations:
                continue
            query = catalog.queries[ref.source]
            amount = read_query(query, credential, catalog.timeout_s)
            observations[key] = Evidence(
                source=ref.source,
                selection=ref.selection,
                as_of=None,
                scope=scope_labels(scope),
                identity=catalog.identity,
                visibility=catalog.visibility,
                snapshot=catalog.snapshot,
                language=query.language,
                query_hash=fingerprint(
                    [catalog.agent, catalog.environment, query.model_dump(exclude={"scope"})]
                ),
                observed_at=datetime.now(UTC).isoformat(),
                amount=str(amount),
            )
    return observations
