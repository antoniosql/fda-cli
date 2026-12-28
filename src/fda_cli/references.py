"""Frozen evidence from approved history (R40) and independent reads (R43)."""

from __future__ import annotations

import math
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Literal

from pydantic import StrictBool, ValidationError, model_validator
from ruamel.yaml import YAML
from ruamel.yaml.error import YAMLError

from fda_cli.config import ConfigError
from fda_cli.suite.models import (
    Label,
    NumericReference,
    NumericScope,
    ResolvedCase,
    StrictModel,
    Timestamp,
)


class Revision(StrictModel):
    source: Label
    scope: NumericScope
    visibility: Label
    revision: Label
    approved: StrictBool
    approved_at: Timestamp | None = None
    amount: Decimal

    @model_validator(mode="after")
    def _valid(self) -> Revision:
        if self.approved and self.approved_at is None:
            raise ValueError("approved revisions require approved_at")
        if not math.isfinite(float(self.amount)):
            raise ValueError("amount outside supported range")
        return self


ScopeKey = tuple[str | None, str | None, str | None, frozenset[str]]


def scope_key(scope: NumericScope) -> ScopeKey:
    # Locale controls answer parsing. It does not identify a different business figure.
    return scope.metric, scope.period, scope.unit, frozenset(scope.filters or ())


def scope_labels(scope: NumericScope) -> dict[str, Any]:
    labels = scope.model_dump(exclude={"locale"}, exclude_none=True)
    if scope.filters:
        labels["filters"] = sorted(scope.filters)
    return labels


class History(StrictModel):
    version: Literal[1]
    identity: Label | None = None
    visibility: Label
    snapshot: Label | None = None
    frozen_at: Timestamp | None = None
    records: list[Revision]

    @model_validator(mode="after")
    def _snapshot(self) -> History:
        if self.frozen_at and not self.snapshot:
            raise ValueError("frozen_at requires an agent data snapshot")
        return self

    def select(
        self, ref: NumericReference, scope: NumericScope, started_at: datetime
    ) -> tuple[Revision | None, str | None]:
        cutoff = min(started_at, self.frozen_at or started_at, ref.as_of or started_at)
        key = scope_key(scope)
        candidates = [
            row
            for row in self.records
            if row.approved
            and row.approved_at
            and row.approved_at <= cutoff
            and row.source == ref.source
            and scope_key(row.scope) == key
        ]
        if not candidates:
            return None, "missing_approval"
        visible = [row for row in candidates if row.visibility == self.visibility]
        if not visible:
            return None, "visibility_mismatch"
        dates = [row.approved_at for row in visible if row.approved_at is not None]
        date = min(dates) if ref.selection == "original" else max(dates)
        chosen = [row for row in visible if row.approved_at == date]
        row = chosen[0]
        if any(other.revision != row.revision for other in chosen) or any(
            other.revision == row.revision
            and (other.approved_at != date or other.amount != row.amount)
            for other in visible
        ):
            return None, "conflicting_approvals"
        return row, None


def load_history(path: Path) -> History:
    try:
        return History.model_validate(YAML(typ="safe").load(path.read_text(encoding="utf-8")))
    except ValidationError as exc:
        fields = [".".join(map(str, e["loc"])) + ": " + e["msg"] for e in exc.errors()]
        raise ConfigError(f"{path}: invalid reference history\n  " + "\n  ".join(fields)) from None
    except (OSError, YAMLError, ValueError, OverflowError):
        raise ConfigError(f"{path}: cannot read reference history. Check UTF-8 YAML.") from None


@dataclass(frozen=True)
class Evidence:
    """Private results record. Observations and approvals have distinct provenance."""

    source: str
    selection: str
    as_of: str | None
    scope: dict[str, Any]
    identity: str | None = None
    visibility: str | None = None
    snapshot: str | None = None
    frozen_at: str | None = None
    revision: str | None = None
    approved_at: str | None = None
    amount: str | None = None
    reason: str | None = None
    language: str | None = None
    query_hash: str | None = None
    observed_at: str | None = None

    def __post_init__(self) -> None:
        # A saved baseline can also come from outside this process.
        if self.amount is not None:
            try:
                if not isinstance(self.amount, str) or not Decimal(self.amount).is_finite():
                    raise ValueError("invalid reference amount")
            except InvalidOperation:
                raise ValueError("invalid reference amount") from None

    @property
    def number(self) -> Decimal | float:
        assert self.amount is not None
        return Decimal(self.amount) if self.selection == "query" else float(self.amount)

    @property
    def available(self) -> bool:
        if self.reason or self.amount is None:
            return False
        if self.selection == "query":
            return bool(self.language and self.query_hash and self.observed_at and self.identity)
        return bool(self.revision and self.approved_at)

    def same_figure(self, other: Evidence) -> bool:
        return (
            self.visibility is not None
            and self.visibility == other.visibility
            and self.scope == other.scope
            and self.source == other.source
            and self.selection == other.selection
            and self.as_of == other.as_of
            and self.language == other.language
            and self.query_hash == other.query_hash
        )

    def same_amount(self, other: Evidence) -> bool:
        return (
            self.amount is not None
            and other.amount is not None
            and Decimal(self.amount) == Decimal(other.amount)
        )


Selections = dict[tuple[NumericReference, ScopeKey], Evidence]


def query_checks(case: ResolvedCase) -> Iterator[tuple[NumericReference, NumericScope]]:
    for check in case.expect:
        spec = check.numeric
        if spec and spec.scope and spec.reference and spec.reference.selection == "query":
            yield spec.reference, spec.scope


def freeze_references(
    cases: Sequence[ResolvedCase],
    history: History | None,
    started_at: datetime,
    *,
    observations: Selections | None = None,
) -> Selections:
    selected: Selections = {}
    for case in cases:
        for check in case.expect:
            spec = check.numeric
            if not spec or not spec.reference or not spec.scope:
                continue
            ref, scope = spec.reference, spec.scope
            key = ref, scope_key(scope)
            if key in selected:
                continue
            if ref.selection == "query":
                observation = observations.get(key) if observations else None
                if not observation or not observation.available:
                    raise ConfigError("missing dynamic reference. Supply --reference-queries.")
                selected[key] = observation
                continue
            row, reason = (
                history.select(ref, scope, started_at) if history else (None, "missing_approval")
            )
            selected[key] = Evidence(
                source=ref.source,
                selection=ref.selection,
                as_of=ref.as_of.isoformat() if ref.as_of else None,
                scope=scope_labels(scope),
                identity=history.identity if history else None,
                visibility=history.visibility if history else None,
                snapshot=history.snapshot if history else None,
                frozen_at=history.frozen_at.isoformat() if history and history.frozen_at else None,
                revision=row.revision if row else None,
                approved_at=row.approved_at.isoformat() if row and row.approved_at else None,
                amount=str(row.amount) if row else None,
                reason=reason,
            )
    return selected
