"""Compare saved evaluations and apply configurable thresholds (R12, R13, R14)."""

from __future__ import annotations

import shutil
from pathlib import Path

from fda_cli.config import GateConfig
from fda_cli.metrics import changes
from fda_cli.results import GateOutcome, RunResult

FAILING = ("fail", "error")


def classify(current: RunResult, baseline: RunResult | None) -> None:
    """Set `baseline_status` on every case of `current`."""
    previous = {c.id: c for c in baseline.cases} if baseline else {}
    compatible, _ = comparable(current, baseline)
    for case in current.cases:
        before = previous.get(case.id)
        if case.status == "incomplete":
            case.baseline_status = "incomplete"
            case.deltas_pp = {}
            continue
        if before and before.status == "incomplete":
            before = None
        case.deltas_pp = changes(case.metrics, before.metrics) if before and compatible else {}
        if case.unstable:
            case.baseline_status = "unstable"
        elif before is None:
            case.baseline_status = "new"
        elif case.status in ("unclear", "not_run", "skipped"):
            case.baseline_status = case.status
        elif before.status == "pass" and case.status in FAILING:
            case.baseline_status = "regression"
        elif before.status in FAILING and case.status == "pass":
            case.baseline_status = "fixed"
        elif case.status in FAILING:
            case.baseline_status = "still_failing"
        else:
            case.baseline_status = "still_passing"


def comparable(current: RunResult, baseline: RunResult | None) -> tuple[bool, str | None]:
    if baseline is None:
        return False, "no baseline found: only absolute rules apply"
    if baseline.meta.judge_hash != current.meta.judge_hash:
        return False, "judge settings changed: baseline comparison skipped"
    previous = {c.id: c for c in baseline.cases}
    for case in current.cases:
        before = previous.get(case.id)
        if (
            before
            and (case.advanced or before.advanced)
            and (not case.evaluation_hash or before.evaluation_hash != case.evaluation_hash)
        ):
            return (
                False,
                f"{case.id} evaluation settings changed or missing: only absolute rules apply",
            )
    return True, None


def evaluate_gate(current: RunResult, baseline: RunResult | None, cfg: GateConfig) -> GateOutcome:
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

    not_run = [c.id for c in current.cases if c.status == "not_run"]
    if not_run:
        out.reasons.append(f"budget exhausted: {len(not_run)} cases not run")
    for case in current.cases:
        if case.status == "incomplete":
            out.reasons.append(
                f"budget exhausted: {case.id} incomplete "
                f"({len(case.attempts)}/{case.repeat} attempts). Increase run.max_questions."
            )

    if ok_to_compare and baseline is not None:
        out.baseline_pass_rate = baseline.pass_rate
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

    out.passed = not out.reasons
    return out


def baseline_file(base_dir: Path, agent: str) -> Path:
    return base_dir / f"{agent}.json"


def load_baseline(path: Path) -> RunResult | None:
    return RunResult.read(path) if path.exists() else None


def update_baseline(results_file: Path, base_dir: Path) -> Path:
    """Save a user-selected run as the agent's local baseline (R14)."""
    result = RunResult.read(results_file)
    target = baseline_file(base_dir, result.meta.agent)
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(results_file, target)
    return target
