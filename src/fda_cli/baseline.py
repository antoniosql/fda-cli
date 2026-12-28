"""Compare saved evaluations and apply configurable thresholds (R12, R13, R14)."""

from __future__ import annotations

import shutil
from collections.abc import Iterator
from dataclasses import asdict
from pathlib import Path

from fda_cli.config import GateConfig
from fda_cli.consistency import conflicts
from fda_cli.metrics import QUERY_KINDS, changes, fingerprint
from fda_cli.performance import evaluate_latency
from fda_cli.results import CaseResult, GateOutcome, RunMeta, RunResult

FAILING = ("fail", "error")


def _same_questions(case: CaseResult, before: CaseResult) -> bool:
    # Compare declared user questions only. Prior agent replies can vary by design.
    return (
        case.agent == before.agent
        and case.question == before.question
        and case.turns == before.turns
    )


def _same_evaluation(case: CaseResult, before: CaseResult) -> bool:
    return (
        isinstance(case.evaluation_hash, str)
        and bool(case.evaluation_hash.strip())
        and case.evaluation_hash == before.evaluation_hash
    )


def _uses_queries(case: CaseResult) -> bool:
    # Older files may have verdicts but lack a declaration count and R11 fingerprint.
    return bool(case.query_checks) or any(
        v.kind in QUERY_KINDS for a in case.attempts for v in a.verdicts
    )


def _comparable_queries(case: CaseResult, before: CaseResult) -> bool:
    if not (_uses_queries(case) or _uses_queries(before)):
        return True
    if (
        not case.query_checks
        or case.query_checks != before.query_checks
        or not _same_evaluation(case, before)
        or case.repeat != before.repeat
    ):
        return False
    # A pooled count could conceal a missing check on one of the repetitions.
    expected: list[tuple[int, str]] | None = None
    for member in (case, before):
        if (
            type(member.repeat) is not int
            or not member.attempts
            or len(member.attempts) != member.repeat
        ):
            return False
        for attempt in member.attempts:
            if attempt.error is not None or attempt.status == "error":
                return False
            checks = []
            for index, verdict in enumerate(attempt.verdicts):
                if verdict.kind in QUERY_KINDS:
                    if verdict.status not in ("pass", "fail"):
                        return False
                    checks.append((index, verdict.kind))
            if len(checks) != member.query_checks or (expected is not None and checks != expected):
                return False
            expected = checks
    return True


def _exclusion(case: CaseResult, before: CaseResult | None) -> str | None:
    """Compare like-for-like evidence before using a pair in either pass rate."""
    if not before:
        return "missing baseline case"
    if not _same_questions(case, before):
        return "different agent or question sequence"
    if not _comparable_queries(case, before):
        return "missing or incompatible generated query checks"
    if case.references.keys() != before.references.keys():
        return "missing reference evidence"
    if (case.references or case.turns) and not _same_evaluation(case, before):
        return "evaluation settings changed or missing"
    if case.references:
        for i, current in case.references.items():
            old = before.references[i]
            if not current.available or not old.available:
                return "missing or ambiguous reference evidence"
            if current.query_hash != old.query_hash:
                return "reference query or destination changed"
            if not current.same_figure(old):
                return "different reference scope, selection or visibility"
            if not current.identity or current.identity != old.identity:
                return "identity changed or missing"
            if (
                not current.snapshot
                or current.snapshot != old.snapshot
                or (current.frozen_at != old.frozen_at)
            ):
                return "snapshot or cutoff changed or missing"
            if current.selection == "query":
                if not current.same_amount(old):
                    return "observed reference amount changed"
                continue
            if (
                old.revision != current.revision
                or old.approved_at != current.approved_at
                or not current.same_amount(old)
            ):
                return "approved revision changed"
        if before.unstable or case.unstable:
            return "unstable case"
    if any(c.status not in ("pass", "fail", "error") for c in (before, case)):
        return "no decisive pair"
    return None


def _data_changed(case: CaseResult, before: CaseResult) -> bool:
    if (
        not case.references
        or not _same_questions(case, before)
        or (case.turns and not _same_evaluation(case, before))
        or not _comparable_queries(case, before)
    ):
        return False
    for i, current in case.references.items():
        old = before.references.get(i)
        if (
            old
            and old.available
            and current.available
            and current.same_figure(old)
            and (
                current.identity == old.identity
                if current.selection == "query"
                else old.revision != current.revision
            )
            and not current.same_amount(old)
        ):
            return True
    return False


def same_access(current: RunMeta, previous: RunMeta) -> bool:
    """Keep R45 profiles and unlabelled runs in separate comparison domains."""
    if current.access is None:
        return previous.access is None
    return (
        current.access == previous.access
        and current.access.observed_rows == current.access.expected_rows
        and current.agent == previous.agent
        and current.environment == previous.environment
        and current.mode == previous.mode
    )


def _paired(current: RunResult, baseline: RunResult) -> bool:
    return current.meta.access is not None or any(
        c.references or c.turns or _uses_queries(c)
        for run in (current, baseline)
        for c in run.cases
    )


def classify(current: RunResult, baseline: RunResult | None) -> None:
    """Set `baseline_status` on every case of `current`."""
    previous = {c.id: c for c in baseline.cases} if baseline else {}
    compatible, _ = comparable(current, baseline)
    foreign = baseline is not None and not same_access(current.meta, baseline.meta)
    paired = baseline is not None and _paired(current, baseline)
    for case in current.cases:
        before = previous.get(case.id)
        case.latency_regression_pct = None
        case.diagnostics = [
            d for d in case.diagnostics if d not in ("data_change", "agent_regression")
        ]
        case.comparison_exclusion = None
        if foreign:
            case.comparison_exclusion = "identity context changed or missing"
        elif paired:
            if before and _data_changed(case, before):
                case.diagnostics.append("data_change")
            case.comparison_exclusion = (
                _exclusion(case, before) if compatible else "incompatible evaluation settings"
            )
        if case.status == "incomplete":
            case.baseline_status = "incomplete"
            case.deltas_pp = {}
            continue
        if before and before.status == "incomplete":
            before = None
        case.deltas_pp = (
            changes(case.metrics, before.metrics)
            if before and compatible and not case.comparison_exclusion
            else {}
        )
        if case.unstable:
            case.baseline_status = "unstable"
        elif before is None:
            case.baseline_status = "new"
        elif case.status in ("unclear", "not_run", "skipped"):
            case.baseline_status = case.status
        elif case.comparison_exclusion:
            case.baseline_status = "excluded"
        elif before.status == "pass" and case.status in FAILING:
            case.baseline_status = "regression"
            if case.status == "fail" and any(
                v.status == "fail" and v.kind == "numeric" and str(i) in case.references
                for attempt in case.attempts
                for i, v in enumerate(attempt.verdicts)
            ):
                case.diagnostics.append("agent_regression")
        elif before.status in FAILING and case.status == "pass":
            case.baseline_status = "fixed"
        elif case.status in FAILING:
            case.baseline_status = "still_failing"
        else:
            case.baseline_status = "still_passing"


def _same_judge(now: RunMeta, old: RunMeta) -> bool:
    return now.judge_hash == old.judge_hash and not any(
        m.judge_model and not m.judge_hash for m in (now, old)
    )


def _latency_pairs(
    current: RunResult, baseline: RunResult
) -> Iterator[tuple[CaseResult, CaseResult]]:
    """Pool timings only for questions with comparable work and transport conditions."""
    now, old = current.meta, baseline.meta
    if (
        not same_access(now, old)
        or not _same_judge(now, old)
        or now.judge_model != old.judge_model
        or now.agent != old.agent
        or now.environment != old.environment
        or now.mode != old.mode
        or not isinstance(now.target_hash, str)
        or not now.target_hash
        or now.target_hash != old.target_hash
        or type(now.concurrency) is not int
        or type(old.concurrency) is not int
        or now.concurrency < 1
        or now.concurrency != old.concurrency
    ):
        return
    previous = {c.id: c for c in baseline.cases}
    for case in current.cases:
        before = previous.get(case.id)
        if (
            before is None
            or case.agent != now.agent
            or before.agent != old.agent
            or not _same_questions(case, before)
            or not _same_evaluation(case, before)
            or not _comparable_queries(case, before)
            or case.repeat != before.repeat
            or any(c.status in ("incomplete", "not_run") for c in (case, before))
            or any(type(c.repeat) is not int or len(c.attempts) != c.repeat for c in (case, before))
        ):
            continue
        if (case.references or before.references) and _exclusion(case, before):
            continue
        yield case, before


def comparable(current: RunResult, baseline: RunResult | None) -> tuple[bool, str | None]:
    if baseline is None:
        return False, "no baseline found: only absolute rules apply"
    if not same_access(current.meta, baseline.meta):
        return False, "identity context changed or missing: only absolute rules apply"
    if not _same_judge(current.meta, baseline.meta):
        return False, "judge settings changed: baseline comparison skipped"
    previous = {c.id: c for c in baseline.cases}
    for case in current.cases:
        before = previous.get(case.id)
        if (
            before
            # R7 and R11 exclusions apply to individual pairs.
            and not (case.turns or before.turns or _uses_queries(case) or _uses_queries(before))
            and bool(case.references) == bool(before.references)
            and (current.meta.access is not None or case.advanced or before.advanced)
            and not _same_evaluation(case, before)
        ):
            return (
                False,
                f"{case.id} evaluation settings changed or missing: only absolute rules apply",
            )
    return True, None


def evaluate_gate(current: RunResult, baseline: RunResult | None, cfg: GateConfig) -> GateOutcome:
    classify(current, baseline)
    out = GateOutcome(passed=True, pass_rate=current.pass_rate)
    ok_to_compare, warning = comparable(current, baseline)
    if warning:
        out.warnings.append(warning)

    if cfg.fail_on_critical:
        critical = [c.id for c in current.cases if c.severity == "critical" and c.status in FAILING]
        if critical:
            out.reasons.append(f"critical cases failing: {', '.join(critical)}")
    if cfg.fail_on_unstable_critical:
        shaky = [c.id for c in current.cases if c.severity == "critical" and c.unstable]
        if shaky:
            out.reasons.append(f"critical cases unstable: {', '.join(shaky)}")

    if cfg.fail_on_missing_query:
        missing = [
            c.id
            for c in current.cases
            if any(
                v.kind in QUERY_KINDS and v.status == "skipped"
                for a in c.attempts
                for v in a.verdicts
            )
        ]
        if missing:
            out.reasons.append(f"missing generated query evidence: {', '.join(missing)}")

    if cfg.fail_on_inconsistent and (stats := current.metrics.get("consistency")):
        for group in stats["groups"]:
            if peers := conflicts(group):
                out.reasons.append(
                    f"inconsistent variants in {group['group']}: {', '.join(sorted(peers))}"
                )

    not_run = [c.id for c in current.cases if c.status == "not_run"]
    if not_run:
        out.reasons.append(f"budget exhausted: {len(not_run)} cases not run")
    for case in current.cases:
        if case.status == "incomplete":
            out.reasons.append(
                f"budget exhausted: {case.id} incomplete "
                f"({len(case.attempts)}/{case.repeat} attempts). Increase run.max_questions."
            )

    if (
        baseline is not None
        and same_access(current.meta, baseline.meta)
        and _paired(current, baseline)
    ):
        previous = {c.id: c for c in baseline.cases}
        pairs = [c for c in current.cases if not c.comparison_exclusion]
        out.compared_cases = len(pairs)
        out.pass_rate = None
        if ok_to_compare:
            out.warnings.extend(
                f"{c.id} excluded: {c.comparison_exclusion}"
                for c in current.cases
                if c.comparison_exclusion
            )
            for removed in sorted(previous.keys() - {c.id for c in current.cases}):
                out.warnings.append(f"{removed} excluded: missing current case")
            if pairs:
                out.pass_rate = sum(c.status == "pass" for c in pairs) / len(pairs)
                out.baseline_pass_rate = sum(previous[c.id].status == "pass" for c in pairs) / len(
                    pairs
                )
            else:
                out.warnings.append("no comparable cases: only absolute rules apply")
                ok_to_compare = False
    elif ok_to_compare and baseline is not None:
        out.baseline_pass_rate = baseline.pass_rate

    if ok_to_compare:
        out.regressions = [c.id for c in current.cases if c.baseline_status == "regression"]
        if cfg.max_new_failures is not None and len(out.regressions) > cfg.max_new_failures:
            out.reasons.append(
                f"{len(out.regressions)} regressions (max {cfg.max_new_failures}): "
                + ", ".join(out.regressions)
            )
        if (
            cfg.max_drop_pp is not None
            and out.pass_rate is not None
            and out.baseline_pass_rate is not None
        ):
            drop = (out.baseline_pass_rate - out.pass_rate) * 100
            if drop > cfg.max_drop_pp:
                out.reasons.append(
                    f"pass rate dropped {drop:.1f} pp "
                    f"({out.baseline_pass_rate:.0%} -> {out.pass_rate:.0%}, max {cfg.max_drop_pp})"
                )

    evaluate_latency(current, _latency_pairs(current, baseline) if baseline else None, cfg, out)
    out.passed = not out.reasons
    return out


def baseline_file(base_dir: Path, agent: str) -> Path:
    return base_dir / f"{agent}.json"


def access_baseline_file(base_dir: Path, meta: RunMeta) -> Path:
    """Never use a private label, account name or source count as a path component."""
    if meta.access is None or meta.access.observed_rows != meta.access.expected_rows:
        raise ValueError("missing or unsuccessful source control")
    key = fingerprint([meta.agent, meta.environment, meta.mode, asdict(meta.access)])
    target = base_dir / "identities" / f"{key}.json"
    if target.resolve() != base_dir.resolve() / "identities" / target.name:
        raise ValueError("invalid identity baseline destination")
    return target


def load_baseline(path: Path) -> RunResult | None:
    return RunResult.read(path) if path.exists() else None


def _complete_profile(result: RunResult) -> bool:
    if not result.meta.finished_at or not result.gate or not result.cases:
        return False
    if len({c.id for c in result.cases}) != len(result.cases):
        return False
    for case in result.cases:
        if (
            case.agent != result.meta.agent
            or case.status not in ("pass", "fail")
            or not case.attempts
            or len(case.attempts) != case.repeat
        ):
            return False
        for attempt in case.attempts:
            if (
                attempt.status not in ("pass", "fail")
                or attempt.error
                or not isinstance(attempt.answer, str)
                or not attempt.answer.strip()
                or not attempt.verdicts
                or any(v.status not in ("pass", "fail") for v in attempt.verdicts)
            ):
                return False
    return True


def update_baseline(results_file: Path, base_dir: Path) -> Path:
    """Save a user-selected run as the agent's local baseline (R14)."""
    result = RunResult.read(results_file)
    if result.meta.access:
        target = access_baseline_file(base_dir, result.meta)
        if not _complete_profile(result):
            raise ValueError("incomplete identity results")
    else:
        agent = result.meta.agent
        if not agent or any(ch in agent for ch in "/\\:"):
            raise ValueError("invalid baseline agent")
        target = baseline_file(base_dir, agent)
        if target.resolve() != base_dir.resolve() / target.name:
            raise ValueError("invalid baseline destination")
    if target.exists() and target.stat().st_nlink > 1:
        raise ValueError("shared baseline destination")
    previous = load_baseline(target)
    if previous is not None and not same_access(result.meta, previous.meta):
        raise ValueError("identity baseline mismatch")
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(results_file, target)
    return target
