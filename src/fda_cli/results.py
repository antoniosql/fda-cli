"""Run results. `results.json` is the source of truth; `results.jsonl` is written as cases finish
so a crash mid-run keeps what was already evaluated (spec: non-functional, reliability)."""

from __future__ import annotations

import json
import os
import re
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from fda_cli import __version__
from fda_cli.metrics import (
    QUERY_KINDS,
    case_metrics,
    conversation_counts,
    query_counts,
    run_metrics,
)
from fda_cli.performance import LatencyComparison, finite_number, latency_stats
from fda_cli.references import Evidence
from fda_cli.suite.models import CASE_ID_PATTERN, ConsistencySpec

CaseStatus = Literal["pass", "fail", "unclear", "error", "not_run", "skipped", "incomplete"]
SCHEMA_VERSION = 2


@dataclass
class VerdictRecord:
    kind: str
    status: str
    reason: str = ""
    details: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.kind in QUERY_KINDS:
            # Older failure reasons could contain the forbidden fragments themselves.
            # Reconstruct only known labels and safe counts when replaying or exporting.
            from fda_cli.assertions.query import QUERY_REASONS

            if self.status not in ("pass", "fail", "skipped"):
                raise ValueError("invalid query verdict status")
            if not isinstance(self.details, dict):
                raise ValueError("invalid query verdict details")
            code = self.details.get("reason_code")
            count = self.details.get("query_count")
            self.reason = ""
            self.details = {}
            if isinstance(code, str) and code in QUERY_REASONS:
                self.reason = QUERY_REASONS[code]
                self.details["reason_code"] = code
            if type(count) is int and count >= 0:
                self.details["query_count"] = count


@dataclass
class TurnRecord:
    """Private cleaned response to a previous question, in declared order."""

    answer: str
    latency_s: float
    task_recoveries: int | None = None

    def __post_init__(self) -> None:
        if (
            not isinstance(self.answer, str)
            or not finite_number(self.latency_s)
            or self.latency_s < 0
            or (
                self.task_recoveries is not None
                and (type(self.task_recoveries) is not int or self.task_recoveries < 0)
            )
        ):
            raise ValueError("invalid prior turn")


@dataclass
class Attempt:
    status: str
    latency_s: float | None = None
    answer: str | None = None  # private evidence in JSON and JSONL
    error: str | None = None
    verdicts: list[VerdictRecord] = field(default_factory=list)
    raw_answer: str | None = None  # Original text before target-specific cleanup, when changed.
    task_recoveries: int | None = None  # None for immediate responses.
    turns: list[TurnRecord] = field(default_factory=list)
    failed_turn: int | None = None  # One-based, including the final question.


@dataclass
class CaseResult:
    id: str
    agent: str
    suite_file: str
    question: str
    severity: str
    tags: list[str]
    policy: str
    status: CaseStatus
    unstable: bool = False
    attempts: list[Attempt] = field(default_factory=list)
    baseline_status: str | None = None  # filled by baseline.classify
    repeat: int | None = None
    evaluation_hash: str | None = None
    advanced: bool = False
    metrics: dict[str, Any] = field(default_factory=dict)
    deltas_pp: dict[str, float] = field(default_factory=dict)
    references: dict[str, Evidence] = field(default_factory=dict)
    diagnostics: list[str] = field(default_factory=list)
    comparison_exclusion: str | None = None
    consistency: dict[str, str] | None = None
    latency_regression_pct: float | None = None
    turns: list[str] = field(default_factory=list)
    query_checks: int = 0  # Number of declared query assertions per attempt (R11).

    def __post_init__(self) -> None:
        if type(self.query_checks) is not int or self.query_checks < 0:
            raise ValueError("invalid query check count")
        if not isinstance(self.turns, list) or any(
            not isinstance(q, str) or not q.strip() for q in self.turns
        ):
            raise ValueError("invalid conversation questions")
        for attempt in self.attempts:
            position = attempt.failed_turn
            if self.turns and attempt.status == "error":
                if type(position) is not int or not 1 <= position <= len(self.turns) + 1:
                    raise ValueError("invalid failed turn")
            elif position is not None:
                raise ValueError("unexpected failed turn")
            completed = position - 1 if position is not None else len(self.turns)
            if len(attempt.turns) != completed:
                raise ValueError("incomplete conversation evidence")
        if self.consistency is not None:
            self.consistency = ConsistencySpec.model_validate(self.consistency).model_dump()
        if not self.metrics:
            self.metrics = case_metrics(self.attempts, self.repeat)
        else:
            # Recalculate from the recorded attempts, including pre-R46 results.
            self.metrics = {**self.metrics, "latency": latency_stats(self.attempts)}
            self.metrics.pop("query_checks", None)
            if checks := query_counts(self.attempts):
                self.metrics["query_checks"] = checks
        if counts := conversation_counts([self]):
            self.metrics["conversations"] = counts
        if self.latency_regression_pct is not None and not finite_number(
            self.latency_regression_pct
        ):
            raise ValueError("invalid case latency change")


@dataclass
class Usage:
    questions_asked: int = 0
    judge_calls: int = 0
    judge_tokens: int | None = None


@dataclass(frozen=True)
class AccessContext:
    """Private identity binding and unfiltered source evidence for one profile (R45)."""

    profile: str
    visibility: str
    snapshot: str
    principal_hash: str
    target_hash: str
    control_hash: str
    expected_rows: int
    observed_rows: int

    def __post_init__(self) -> None:
        for label in (self.profile, self.visibility, self.snapshot):
            if not isinstance(label, str) or not label.strip() or not label.isprintable():
                raise ValueError("invalid access label")
        if not re.fullmatch(CASE_ID_PATTERN, self.profile):
            raise ValueError("invalid access profile")
        for digest in (self.principal_hash, self.target_hash, self.control_hash):
            if not isinstance(digest, str) or not re.fullmatch("[a-f0-9]{64}", digest):
                raise ValueError("invalid access fingerprint")
        if any(type(n) is not int or n < 0 for n in (self.expected_rows, self.observed_rows)):
            raise ValueError("invalid source count")


@dataclass
class RunMeta:
    agent: str
    environment: str
    mode: str
    started_at: str
    finished_at: str | None = None
    git_sha: str | None = None
    git_ref: str | None = None
    judge_model: str | None = None
    judge_hash: str | None = None
    tool_version: str = __version__
    schema_version: int = SCHEMA_VERSION
    access: AccessContext | None = None
    target_hash: str | None = None
    concurrency: int | None = None


@dataclass
class GateOutcome:
    """Threshold decision captured at evaluation time, including the comparison context."""

    passed: bool
    reasons: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    pass_rate: float | None = None
    baseline_pass_rate: float | None = None
    compared_cases: int | None = None
    regressions: list[str] = field(default_factory=list)
    latency: LatencyComparison | None = None

    def __post_init__(self) -> None:
        if self.latency is None:
            return
        if (
            not isinstance(self.latency, dict)
            or set(self.latency) != LatencyComparison.__required_keys__
        ):
            raise ValueError("invalid latency comparison")
        count = self.latency["compared_cases"]
        if type(count) is not int or count < 0:
            raise ValueError("invalid latency comparison count")
        for key, value in self.latency.items():
            if value is not None and (
                not finite_number(value) or (key.endswith("_s") and value < 0)
            ):
                raise ValueError("invalid latency comparison value")


@dataclass
class RunResult:
    meta: RunMeta
    cases: list[CaseResult] = field(default_factory=list)
    usage: Usage = field(default_factory=Usage)
    gate: GateOutcome | None = None  # absent in older files and runs that stopped before scoring

    @property
    def metrics(self) -> dict[str, Any]:
        return run_metrics(self.cases)

    def count(self, status: str) -> int:
        return sum(1 for c in self.cases if c.status == status)

    @property
    def pass_rate(self) -> float | None:
        decisive = [c for c in self.cases if c.status in ("pass", "fail", "error")]
        if not decisive:
            return None
        return sum(c.status == "pass" for c in decisive) / len(decisive)

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        if self.meta.access is None:
            del data["meta"]["access"]
        return {**data, "metrics": self.metrics}

    def write(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(self.to_dict(), ensure_ascii=False, indent=2), "utf-8")

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> RunResult:
        meta = {"schema_version": 1, **data["meta"]}
        if "judge_deployment" in meta:  # Older v1 and pre-release v2 files.
            meta.setdefault("judge_model", meta.pop("judge_deployment"))
        if meta["schema_version"] not in (1, SCHEMA_VERSION):
            raise ValueError("unsupported results schema")
        if "access" in meta:
            if meta["schema_version"] != SCHEMA_VERSION or not isinstance(meta["access"], dict):
                raise ValueError("invalid identity results")
            meta["access"] = AccessContext(**meta["access"])
        cases = []
        for c in data.get("cases", []):
            if not isinstance(c, dict) or not all(
                isinstance(a, dict) and isinstance(a.get("turns", []), list)
                for a in c.get("attempts", [])
            ):
                raise ValueError("invalid case or attempt in results")
            attempts = [
                Attempt(
                    **{k: v for k, v in a.items() if k not in ("verdicts", "turns")},
                    verdicts=[VerdictRecord(**v) for v in a.get("verdicts", [])],
                    turns=[TurnRecord(**t) for t in a.get("turns", [])],
                )
                for a in c.get("attempts", [])
            ]
            refs = c.get("references", {})
            if not isinstance(refs, dict):
                raise ValueError("invalid reference evidence")
            references = {i: Evidence(**e) for i, e in refs.items()}
            cases.append(CaseResult(**{**c, "attempts": attempts, "references": references}))
        return cls(
            meta=RunMeta(**meta),
            cases=cases,
            usage=Usage(**data.get("usage", {})),
            gate=GateOutcome(**data["gate"]) if data.get("gate") is not None else None,
        )

    @classmethod
    def read(cls, path: Path) -> RunResult:
        return cls.from_dict(json.loads(path.read_text("utf-8")))


def now_iso() -> str:
    return datetime.now(UTC).isoformat()


def git_context() -> tuple[str | None, str | None]:
    """Commit and ref from GitHub Actions or Azure DevOps, if present."""
    sha = os.environ.get("GITHUB_SHA") or os.environ.get("BUILD_SOURCEVERSION")
    ref = os.environ.get("GITHUB_REF") or os.environ.get("BUILD_SOURCEBRANCH")
    return sha, ref


class JsonlWriter:
    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self._fh = path.open("w", encoding="utf-8")

    def write(self, case: CaseResult) -> None:
        self._fh.write(json.dumps(asdict(case), ensure_ascii=False) + "\n")
        self._fh.flush()

    def close(self) -> None:
        self._fh.close()
