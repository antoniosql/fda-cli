"""Local business material and private review records for benchmark drafting (R41)."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import AfterValidator, Field, model_validator

from fda_cli.metrics import fingerprint
from fda_cli.references import scope_key
from fda_cli.suite.models import CASE_ID_PATTERN, Label, NumericScope, StrictModel


def _require_metric(scope: NumericScope) -> NumericScope:
    if not scope.metric:
        raise ValueError("benchmark scope requires a metric")
    return scope


Scope = Annotated[NumericScope, AfterValidator(_require_metric)]
Tolerance = Annotated[float, Field(strict=True, ge=0, allow_inf_nan=False)]


class ReportRow(StrictModel):
    source: Label
    scope: Scope
    revision: Label | None = None
    value: float = Field(strict=True, allow_inf_nan=False)


class _Topic(StrictModel):
    id: str = Field(pattern=CASE_ID_PATTERN)
    definition: Label | None = None
    revision: Label | None = None


class Request(_Topic):
    scope: Scope
    question: Label | None = None


class Material(StrictModel):
    version: Literal[1]
    agent: Label
    requests: list[Request] = Field(min_length=1)
    evidence: list[ReportRow] = Field(default_factory=list)

    @model_validator(mode="after")
    def _unique_ids(self) -> Material:
        ids = [r.id + suffix for r in self.requests for suffix in ("", "-alt")]
        if len(set(ids)) != len(ids):
            raise ValueError("duplicate case id, including generated -alt ids")
        return self


class ProposedNumeric(StrictModel):
    """Only independent evidence can supply the expected value."""

    scope: Scope
    abs_tol: Tolerance | None = None
    rel_tol: Tolerance | None = None


class Candidate(_Topic):
    question: Label
    numeric: ProposedNumeric
    state: Literal["pending", "approved", "rejected", "deferred"] = "pending"
    approval: str | None = None


class Draft(StrictModel):
    draft_version: Literal[1]
    agent: Label
    evidence: list[ReportRow]
    candidates: list[Candidate] = Field(min_length=1)

    @model_validator(mode="after")
    def _unique_ids(self) -> Draft:
        if len({c.id for c in self.candidates}) != len(self.candidates):
            raise ValueError("duplicate case id in draft")
        return self

    def supporting_rows(self, candidate: Candidate) -> list[ReportRow]:
        key = scope_key(candidate.numeric.scope)
        return [
            row
            for row in self.evidence
            if row.revision == candidate.revision and scope_key(row.scope) == key
        ]

    def approval_key(self, candidate: Candidate) -> str:
        # Bind the decision to the exact case and every matching report row.
        return fingerprint(
            [
                self.agent,
                candidate.model_dump(exclude={"state", "approval"}),
                [row.model_dump() for row in self.supporting_rows(candidate)],
            ]
        )

    def evidence_gap(self, candidate: Candidate) -> str | None:
        values = {row.value for row in self.supporting_rows(candidate)}
        if not values:
            return "missing evidence for this scope and revision"
        if len(values) > 1:
            return "conflicting evidence for this scope and revision"
        return None
