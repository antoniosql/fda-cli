"""Orchestrate reviewed, isolated evaluations of a single published agent (R45)."""

from __future__ import annotations

import argparse
import asyncio
import sys
from contextlib import ExitStack
from pathlib import Path
from typing import TYPE_CHECKING

from fda_cli import exit_codes
from fda_cli.assertions import EvalContext
from fda_cli.baseline import access_baseline_file, evaluate_gate, load_baseline, same_access
from fda_cli.config import Config, ConfigError, Environment, load_config
from fda_cli.fabric.reference_base import ReferenceFailure, scalar
from fda_cli.identity_comparison import (
    ACCEPTED,
    AGREED,
    Assessment,
    Comparison,
    Decision,
    Pair,
    ProfileResult,
    assess,
    compare,
)
from fda_cli.identity_plan import IdentityPlan, bind_plan, load_plan
from fda_cli.metrics import fingerprint
from fda_cli.query_catalog import read_query
from fda_cli.reporters.identities import render
from fda_cli.results import (
    AccessContext,
    CaseResult,
    JsonlWriter,
    RunMeta,
    RunResult,
    git_context,
    now_iso,
)
from fda_cli.runner import FatalTargetError, Runner
from fda_cli.suite.models import ResolvedCase

if TYPE_CHECKING:
    from fda_cli.identity_auth import BoundCredential


def _controls(
    plan: IdentityPlan, credentials: dict[str, BoundCredential], profiles: list[ProfileResult]
) -> None:
    """Each caller must read the same source successfully before the first question."""
    for i, profile in enumerate(profiles):
        bound = credentials[profile.profile]
        try:
            count = scalar(read_query(plan.control, bound.credential, 30))
            if count < 0 or count != count.to_integral_value():
                raise ReferenceFailure("expected a nonnegative row count")
        except ReferenceFailure:
            profiles[i] = profile.model_copy(update={"control": "error"})
            return
        profiles[i] = profile.model_copy(
            update={
                "observed_rows": int(count),
                "control": "match" if count == profile.expected_rows else "mismatch",
            }
        )


def _prepare(
    plan: IdentityPlan,
    profile: ProfileResult,
    bound: BoundCredential,
    environment: Environment,
    baseline_dir: Path,
) -> tuple[RunMeta, RunResult | None]:
    assert profile.observed_rows is not None
    context = AccessContext(
        profile=profile.profile,
        visibility=profile.visibility,
        snapshot=plan.snapshot,
        principal_hash=bound.principal_hash,
        target_hash=fingerprint(
            [environment.workspace_id, environment.data_agent_id, environment.endpoint]
        ),
        control_hash=fingerprint(plan.control.model_dump(mode="json")),
        expected_rows=profile.expected_rows,
        observed_rows=profile.observed_rows,
    )
    sha, ref = git_context()
    meta = RunMeta(
        agent=plan.profiles[profile.profile].agent,
        environment=plan.environment,
        mode="remote",
        started_at=now_iso(),
        git_sha=sha,
        git_ref=ref,
        access=context,
        target_hash=context.target_hash,
    )
    try:
        baseline = load_baseline(access_baseline_file(baseline_dir, meta))
    except (ValueError, KeyError, TypeError, OSError):
        raise ConfigError("cannot read the private identity baseline") from None
    if baseline and not same_access(meta, baseline.meta):
        raise ConfigError("the identity baseline does not belong to this profile")
    return meta, baseline


def _evaluate(
    cfg: Config,
    endpoint: str,
    bound: BoundCredential,
    cases: list[ResolvedCase],
    meta: RunMeta,
    baseline: RunResult | None,
    folder: Path,
) -> tuple[RunResult, dict[str, Assessment]]:
    from fda_cli.targets.mcp_remote import McpRemoteTarget

    folder.mkdir(mode=0o700)
    stream = JsonlWriter(folder / "results.jsonl")
    completed: dict[str, CaseResult] = {}

    def record(case: CaseResult) -> None:
        for attempt in case.attempts:
            if attempt.error:
                attempt.error = "target error"
        completed[case.id] = case
        stream.write(case)

    try:
        target = McpRemoteTarget(
            endpoint, bound.credential, timeout_s=cfg.run.timeout_s, retries=cfg.run.retries
        )
        runner = Runner(
            target,
            EvalContext(),
            concurrency=cfg.run.concurrency,
            max_questions=cfg.run.max_questions,
            on_case_done=record,
        )
        meta.started_at = now_iso()
        meta.concurrency = cfg.run.concurrency
        try:
            result = RunResult(meta, asyncio.run(runner.run(cases)))
        except FatalTargetError:
            # Only completed evidence is usable. Other scheduled requests may
            # already have started when the transport cancelled its siblings.
            result = RunResult(meta, list(completed.values()))
            result.usage.questions_asked = runner.questions_asked
            partial = {
                c.id: assess(c, completed[c.id]) if c.id in completed else Assessment("incomplete")
                for c in cases
            }
            return result, partial
    finally:
        stream.close()
    result.meta.finished_at = now_iso()
    result.usage.questions_asked = runner.questions_asked
    reviewed = {c.id: assess(c, row) for c, row in zip(cases, result.cases, strict=True)}
    gate = evaluate_gate(result, baseline, cfg.gate)
    for key, review in reviewed.items():
        if review.outcome not in ACCEPTED:
            gate.reasons.append(f"{key} failed identity checks ({review.outcome})")
            gate.passed = False
    result.gate = gate
    result.write(folder / "results.json")
    return result, reviewed


def _run(
    plan: IdentityPlan,
    cfg: Config,
    environment: Environment,
    cases: dict[str, list[ResolvedCase]],
    baseline_dir: Path,
    output: Path,
    planned: int,
) -> Comparison:
    from fda_cli.identity_auth import IdentityAuthError, resolve_credentials

    profiles = [
        ProfileResult(profile=name, visibility=p.visibility, expected_rows=p.visible_rows)
        for name, p in plan.profiles.items()
    ]
    asked = 0

    def report(decision: Decision, pairs: list[Pair] | None = None) -> Comparison:
        return Comparison(
            decision=decision,
            planned=planned,
            asked=asked,
            profiles=profiles,
            pairs=pairs or [],
            snapshot=plan.snapshot,
        )

    if planned > cfg.run.max_questions:
        return report("insufficient_budget")
    with ExitStack() as stack:
        try:
            credentials = resolve_credentials(plan)
            for bound in credentials.values():
                stack.callback(bound.close)
            _controls(plan, credentials, profiles)
        except IdentityAuthError:
            return report("authentication_error")
        if any(p.control == "error" for p in profiles):
            return report("control_error")
        if any(p.control != "match" for p in profiles):
            return report("control_mismatch")
        prepared = [
            _prepare(plan, p, credentials[p.profile], environment, baseline_dir) for p in profiles
        ]
        assessments = []
        for i, (meta, previous) in enumerate(prepared):
            profile = profiles[i]
            result, reviews = _evaluate(
                cfg,
                environment.endpoint,
                credentials[profile.profile],
                cases[profile.profile],
                meta,
                previous,
                output / f"profile-{i + 1}",
            )
            asked += result.usage.questions_asked
            assessments.append(reviews)
            profiles[i] = profile.model_copy(
                update={
                    "cases": {key: v.outcome for key, v in reviews.items()},
                    "gate_passed": result.gate.passed if result.gate else None,
                }
            )
            if not result.gate:
                return report("target_error")
        pairs = compare(assessments)
        passed = all(p.gate_passed for p in profiles) and all(p.relation in AGREED for p in pairs)
        if any("target_error" in p.cases.values() for p in profiles):
            return report("target_error", pairs)
        return report("passed" if passed else "failed", pairs)


def _write(path: Path, text: str) -> None:
    with path.open("x", encoding="utf-8") as file:
        file.write(text)


def execute(args: argparse.Namespace) -> int:
    """The replay path reads a private comparison only. It never loads an identity."""
    if args.identity_command == "report":
        try:
            report = Comparison.model_validate_json(args.results.read_bytes(), strict=True)
            text = render(report, args.format)
            if args.out:
                _write(args.out, text)
            else:
                sys.stdout.write(text)
        except (ValueError, OSError):
            raise ConfigError("check comparison.json and choose a new report file") from None
        return exit_codes.OK

    plan = load_plan(args.plan)
    config_path = Path(args.config)
    try:
        cfg = load_config(config_path)
    except ConfigError:
        raise ConfigError("cannot load comparison configuration. Check --config.") from None
    cases = bind_plan(plan, cfg, config_path)
    planned = sum(c.repeat for group in cases.values() for c in group)
    if args.identity_command == "validate":
        print(
            f"OK: {len(cases)} profiles · {len(plan.cases)} cases · "
            f"{planned} questions · {len(cases)} source reads"
        )
        return exit_codes.OK
    try:
        environment = cfg.environment(next(iter(plan.profiles.values())).agent, plan.environment)
    except ConfigError:
        raise ConfigError("check the configured target and environment variables") from None
    output: Path = args.out
    try:
        output.mkdir(mode=0o700, parents=True, exist_ok=True)
        if output.is_symlink() or any(output.iterdir()):
            raise ConfigError("choose a new or empty --out directory for each comparison")
        report = _run(
            plan, cfg, environment, cases, config_path.parent / cfg.baseline.path, output, planned
        )
        _write(output / "comparison.json", report.model_dump_json(indent=2) + "\n")
        _write(output / "report.md", render(report, "md"))
        _write(output / "junit.xml", render(report, "junit"))
    except OSError:
        raise ConfigError("cannot save the comparison. Check the output directory.") from None
    sys.stdout.write(render(report, "terminal"))
    return report.exit_code
