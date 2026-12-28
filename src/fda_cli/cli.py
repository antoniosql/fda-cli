"""Validate, run and compare evaluations of published Fabric Data Agents."""

from __future__ import annotations

import argparse
import asyncio
import os
import sys
from collections.abc import Awaitable, Iterator, Sequence
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, TypeVar

if TYPE_CHECKING:
    from fda_cli.assertions import EvalContext
    from fda_cli.assertions.judge import LLMJudge
    from fda_cli.suite.models import ResolvedCase

from fda_cli import __version__, exit_codes
from fda_cli.config import DEFAULT_CONFIG_FILE, Config, ConfigError, load_config


def _err(msg: str) -> None:
    print(f"fda-cli: {msg}", file=sys.stderr)


@contextmanager
def _environment_file(path: Path | None) -> Iterator[None]:
    """Apply only missing settings for this invocation. Never search for a .env."""
    if path is None:
        yield
        return

    from dotenv.parser import parse_stream

    added: list[str] = []
    try:
        try:
            with path.open(encoding="utf-8-sig") as stream:
                # Parse literals without interpolation or logging rejected input.
                values = {}
                for entry in parse_stream(stream):
                    if entry.error:
                        raise ConfigError(
                            f"{path}:{entry.original.line}: invalid environment entry"
                        )
                    if entry.key is not None and entry.value is not None:
                        values[entry.key] = entry.value
            for name, value in values.items():
                if name not in os.environ:
                    os.environ[name] = value
                    added.append(name)
        except (OSError, ValueError):
            raise ConfigError(f"cannot load environment file: {path}") from None
        yield
    finally:
        for name in added:
            os.environ.pop(name, None)


# --------------------------------------------------------------------------- project


def cmd_init(args: argparse.Namespace) -> int:
    from fda_cli.project import init_project

    init_project(args.directory)
    print(f"Created a starter project in {args.directory.resolve()}")
    print("From that directory, run fda-cli validate to check the suite.")
    print("Copy .env.example to .env if needed and set the workspace and agent IDs.")
    print("Edit tests/agents/sales/core.yaml for your data and sign in with az login.")
    print("fda-cli run --env-file .env --agent sales --env local")
    return exit_codes.OK


def cmd_validate(args: argparse.Namespace) -> int:
    from fda_cli.query_catalog import bind_catalog
    from fda_cli.references import load_history
    from fda_cli.suite.loader import load_suites

    if args.references:
        load_history(args.references)
    cfg: Config | None = None
    config_path = Path(args.config)
    if config_path.exists():
        try:
            cfg = load_config(config_path)
        except ConfigError as exc:
            _err(str(exc))
            return exit_codes.CONFIG_ERROR

    paths = [Path(p) for p in args.paths]
    if not paths and cfg is not None:
        base = config_path.parent
        paths = [base / a.suites for a in cfg.agents.values()]
    if not paths:
        _err("no suite paths given and no fda-cli.yaml found")
        return exit_codes.CONFIG_ERROR

    result = load_suites(paths)
    for problem in result.problems:
        print(problem, file=sys.stderr)
    if cfg is not None:
        unknown = sorted({c.agent for c in result.cases} - set(cfg.agents))
        for agent in unknown:
            print(f"suite agent '{agent}' is not defined in {config_path}", file=sys.stderr)
        if unknown:
            return exit_codes.CONFIG_ERROR
    if not result.ok:
        return exit_codes.CONFIG_ERROR
    bind_catalog(args.reference_queries, result.cases, cfg)
    for case in result.cases:
        location = f"{case.suite_file} [{case.id}]"
        queries = sorted({a.kind for a in case.expect if a.kind.startswith("query_")})
        if queries:
            print(
                f"warning: {location} checks for {', '.join(queries)} require generated queries. "
                "The CLI skips these checks if the target supplies no usable query evidence.",
                file=sys.stderr,
            )
        if case.turns:
            cost = len(case.questions)
            print(
                f"warning: {location} client-managed conversation with prior turns uses "
                f"{cost} questions per attempt (repeat {case.repeat}, "
                f"{cost * case.repeat} questions total).",
                file=sys.stderr,
            )
    count = len(result.cases)
    files = len({c.suite_file for c in result.cases})
    print(f"OK: {count} case{'s' if count != 1 else ''} in {files} file{'s' if files != 1 else ''}")
    return exit_codes.OK


# --------------------------------------------------------------------------- run


def _build_judge(cfg: Config) -> LLMJudge | None:
    from fda_cli.assertions.judge import DEFAULT_PROMPT, LLMJudge

    if not cfg.judge.configured:
        return None
    prompt = DEFAULT_PROMPT
    if cfg.judge.prompt_file:
        prompt = Path(cfg.judge.prompt_file).read_text(encoding="utf-8")
    return LLMJudge(cfg.judge, prompt=prompt, retries=cfg.run.retries, timeout_s=cfg.run.timeout_s)


def _evaluation_context(cfg: Config, cases: Sequence[ResolvedCase]) -> EvalContext:
    from fda_cli.assertions import EvalContext
    from fda_cli.assertions.scored import prepare_scorers

    judge = (
        _build_judge(cfg)
        if any(c.needs_judge or any(a.refusal for a in c.expect) for c in cases)
        else None
    )
    if judge is None and any(c.needs_judge for c in cases):
        raise ConfigError("selected checks require judge.endpoint and judge.model")
    return EvalContext(
        judge=judge,
        scorers=prepare_scorers(cases, judge),
        limit=asyncio.Semaphore(cfg.run.concurrency),
    )


T = TypeVar("T")


async def _with_judge(ctx: EvalContext, action: Awaitable[T]) -> T:
    try:
        return await action
    finally:
        if ctx.judge and hasattr(ctx.judge, "aclose"):
            await ctx.judge.aclose()


def cmd_calibrate(args: argparse.Namespace) -> int:
    from fda_cli.calibration import calibrate
    from fda_cli.judge_usage import JudgeFailure
    from fda_cli.suite.calibration import load_calibration

    try:
        path = Path(args.file)
        dataset = load_calibration(path)
        cfg = load_config(Path(args.config))
        cases = dataset.resolve(path)
        ctx = _evaluation_context(cfg, cases)
        asyncio.run(_with_judge(ctx, calibrate(dataset, cases, ctx, cfg.judge, Path(args.out))))
    except (ConfigError, ValueError, OSError) as exc:
        _err(str(exc))
        return exit_codes.CONFIG_ERROR
    except JudgeFailure as exc:
        _err(str(exc))
        return exit_codes.INFRA_ERROR
    return exit_codes.OK


def cmd_run(args: argparse.Namespace) -> int:
    from fda_cli.auth import make_credential
    from fda_cli.baseline import baseline_file, evaluate_gate, load_baseline
    from fda_cli.fabric.reference_base import ReferenceFailure
    from fda_cli.judge_usage import JudgeFailure
    from fda_cli.metrics import fingerprint, judge_hash
    from fda_cli.query_catalog import bind_catalog, read_queries
    from fda_cli.references import load_history
    from fda_cli.reporters import junit, markdown
    from fda_cli.reporters.summary import (
        case_counts,
        consistency_summary,
        diagnostics,
        metrics_summary,
        percentage,
    )
    from fda_cli.results import JsonlWriter, RunMeta, RunResult, git_context, now_iso
    from fda_cli.runner import FatalTargetError, Runner, question_plan
    from fda_cli.suite.loader import load_suites
    from fda_cli.targets.mcp_remote import McpRemoteTarget

    config_path = Path(args.config)
    try:
        cfg = load_config(config_path)
        environment = cfg.environment(args.agent, args.env)
    except ConfigError as exc:
        _err(str(exc))
        return exit_codes.CONFIG_ERROR

    if args.mode == "native":
        _err("native mode is unavailable. Use remote mode with a published agent")
        return exit_codes.CONFIG_ERROR

    suites_dir = config_path.parent / cfg.agents[args.agent].suites
    loaded = load_suites(
        [suites_dir], agent=args.agent, tags=args.tags or (), severities=args.severity or ()
    )
    for problem in loaded.problems:
        print(problem, file=sys.stderr)
    if not loaded.ok:
        return exit_codes.CONFIG_ERROR
    if not loaded.cases:
        _err("no cases selected")
        return exit_codes.CONFIG_ERROR

    base_path = (
        Path(args.baseline)
        if args.baseline
        else baseline_file(config_path.parent / cfg.baseline.path, args.agent)
    )
    out_dir = Path(args.out)
    if (
        args.references
        or args.reference_queries
        or any(a.numeric and a.numeric.reference for c in loaded.cases for a in c.expect)
    ):
        inputs = {base_path, config_path, *(Path(c.suite_file) for c in loaded.cases)}
        if args.references:
            inputs.add(args.references)
        if args.reference_queries:
            inputs.add(args.reference_queries)
        for name in ("results.json", "results.jsonl", "report.md", "junit.xml"):
            output = out_dir / name
            if output.exists() and any(p.exists() and output.samefile(p) for p in inputs):
                _err(
                    "output would replace an input or baseline. Choose a different --out directory."
                )
                return exit_codes.CONFIG_ERROR
    try:
        baseline = load_baseline(base_path)
    except (ValueError, KeyError, TypeError, OSError):
        _err("cannot read baseline. Check the path and supply a version 1 or 2 results.json.")
        return exit_codes.CONFIG_ERROR
    if baseline and baseline.meta.access is not None:
        _err("this baseline belongs to an identity profile. Use identities run.")
        return exit_codes.CONFIG_ERROR

    try:
        catalog = bind_catalog(args.reference_queries, loaded.cases, cfg, args.env)
        history = load_history(args.references) if args.references else None
        ctx = _evaluation_context(cfg, loaded.cases)
        judge = ctx.judge
    except (ConfigError, OSError, ValueError) as exc:
        _err(str(exc))
        return exit_codes.CONFIG_ERROR
    try:
        credential = make_credential(cfg.auth.method)
    except Exception:
        if cfg.auth.method == "service_principal":
            _err(
                "cannot initialise Fabric application authentication. Check AZURE_TENANT_ID, "
                "AZURE_CLIENT_ID and either AZURE_CLIENT_SECRET or AZURE_CLIENT_CERTIFICATE_PATH."
            )
        else:
            _err("cannot initialise Fabric authentication. Check auth.method and identity.")
        return exit_codes.INFRA_ERROR

    sha, ref = git_context()
    result = RunResult(
        meta=RunMeta(
            agent=args.agent,
            environment=args.env,
            mode=args.mode,
            started_at=now_iso(),
            git_sha=sha,
            git_ref=ref,
            judge_model=judge.model if judge else None,
            judge_hash=judge_hash(ctx, cfg.judge, loaded.cases),
            target_hash=fingerprint(
                [
                    environment.workspace_id,
                    environment.data_agent_id,
                    environment.endpoint,
                    cfg.auth.method,
                ]
            ),
            concurrency=cfg.run.concurrency,
        )
    )
    observations = None
    if catalog:
        plan = question_plan(loaded.cases, cfg.run.max_questions)
        try:
            observations = read_queries(catalog, (c for c, count in plan if count), credential)
        except ReferenceFailure as exc:
            _err(str(exc))
            return exit_codes.INFRA_ERROR
    target = McpRemoteTarget(
        environment.endpoint, credential, timeout_s=cfg.run.timeout_s, retries=cfg.run.retries
    )
    jsonl = JsonlWriter(out_dir / "results.jsonl")
    runner = Runner(
        target,
        ctx,
        concurrency=cfg.run.concurrency,
        max_questions=cfg.run.max_questions,
        on_case_done=jsonl.write,
    )
    try:
        run = runner.run(
            loaded.cases,
            history=history,
            observations=observations,
            started_at=datetime.fromisoformat(result.meta.started_at),
        )
        result.cases = asyncio.run(_with_judge(ctx, run))
    except (FatalTargetError, JudgeFailure) as exc:
        _err(str(exc))
        return exit_codes.INFRA_ERROR
    finally:
        jsonl.close()
    result.meta.finished_at = now_iso()
    result.usage.questions_asked = runner.questions_asked
    result.usage.judge_calls = ctx.judge_calls
    result.usage.judge_tokens = ctx.usage.tokens

    for hint in sorted(runner.target_hints):
        _err(hint)
    if result.cases and all(c.status == "error" for c in result.cases):
        result.write(out_dir / "results.json")
        _err("every case failed with a target error. Inspect the private results.json.")
        return exit_codes.INFRA_ERROR

    gate = evaluate_gate(result, baseline, cfg.gate)
    result.gate = gate

    result.write(out_dir / "results.json")
    details = cfg.report.comment_details or args.details
    (out_dir / "report.md").write_text(markdown.render(result, gate, details=details), "utf-8")
    (out_dir / "junit.xml").write_text(junit.render(result), "utf-8")

    status = "PASSED" if gate.passed else "FAILED"
    print(f"{args.agent} ({args.env}) · {case_counts(result)}")
    print(f"Pass rate {percentage(result.pass_rate)} · thresholds {status}")
    metrics = result.metrics
    for line in metrics_summary(result, metrics=metrics):
        print(line)
    if stats := metrics.get("consistency"):
        for line in consistency_summary(stats):
            print(line)
    for case in result.cases:
        if labels := diagnostics(case):
            print(f"  {case.id}: {', '.join(labels)}")
    for outcome, label in (("fail", "Failed"), ("unclear", "Unclear")):
        checks = {
            v.kind
            for case in result.cases
            for attempt in case.attempts
            for v in attempt.verdicts
            if v.status == outcome
        }
        if checks:
            print(
                f"  {label} checks: {', '.join(sorted(checks))}. Review attempts in results.json."
            )
    for reason in gate.reasons:
        print(f"  failed: {reason}")
    for warning in gate.warnings:
        print(f"  warning: {warning}")
    print(f"Report: {out_dir / 'report.md'}")
    return exit_codes.OK if gate.passed else exit_codes.GATE_FAILED


# --------------------------------------------------------------------------- other commands


def cmd_import(args: argparse.Namespace) -> int:
    from fda_cli.suite.importer import csv_to_suite, write_suite

    try:
        data = csv_to_suite(Path(args.csv).read_text(encoding="utf-8-sig"), args.agent)
    except (OSError, ValueError) as exc:
        _err(str(exc))
        return exit_codes.CONFIG_ERROR
    out = Path(args.out or f"tests/agents/{args.agent}/imported.yaml")
    write_suite(data, out)
    print(f"wrote {len(data['cases'])} cases to {out}")
    return exit_codes.OK


def cmd_report(args: argparse.Namespace) -> int:
    from fda_cli.reporters import junit, markdown
    from fda_cli.results import RunResult

    try:
        result = RunResult.read(Path(args.results))
    except (ValueError, TypeError, KeyError, OSError):
        _err("cannot read results, expected a version 1 or 2 results file")
        return exit_codes.CONFIG_ERROR
    if args.format == "junit":
        text = junit.render(result)
    else:
        text = markdown.render(result, result.gate, details=args.details)
    if args.out:
        Path(args.out).write_text(text, "utf-8")
    else:
        sys.stdout.write(text)
    return exit_codes.OK


def cmd_baseline_update(args: argparse.Namespace) -> int:
    from fda_cli.baseline import update_baseline

    if args.dir:
        base_dir = Path(args.dir)
    elif Path(args.config).exists():
        try:
            cfg = load_config(Path(args.config))
        except ConfigError as exc:
            _err(str(exc))
            return exit_codes.CONFIG_ERROR
        base_dir = Path(args.config).parent / cfg.baseline.path
    else:
        base_dir = Path(".fda-cli/baselines")
    try:
        target = update_baseline(Path(args.results_from), base_dir)
    except (OSError, ValueError, TypeError, KeyError):
        _err("cannot update baseline. Check the results.json file and destination directory.")
        return exit_codes.CONFIG_ERROR
    print(f"baseline updated: {target}")
    return exit_codes.OK


def cmd_identities(args: argparse.Namespace) -> int:
    from fda_cli.identities import execute

    return execute(args)


def cmd_not_yet(args: argparse.Namespace) -> int:
    _err(f"{args.command} is unavailable in this version")
    return exit_codes.CONFIG_ERROR


# --------------------------------------------------------------------------- parser


def build_parser() -> argparse.ArgumentParser:
    from fda_cli.benchmark import configure_benchmark

    def with_env_file(sp: argparse.ArgumentParser) -> None:
        sp.add_argument(
            "--env-file",
            type=Path,
            default=argparse.SUPPRESS,
            help="load a .env file for this command (shell variables take precedence)",
        )

    p = argparse.ArgumentParser(
        prog="fda-cli",
        description="Test Microsoft Fabric Data Agents, measure answer stability and compare runs.",
        epilog="Start with 'fda-cli init'. Use 'fda-cli COMMAND --help' for options.",
    )
    p.add_argument("--version", action="version", version=f"fda-cli {__version__}")
    with_env_file(p)
    sub = p.add_subparsers(dest="command", metavar="COMMAND", required=True)

    def with_config(sp: argparse.ArgumentParser) -> None:
        with_env_file(sp)
        sp.add_argument("--config", default=DEFAULT_CONFIG_FILE, help="path to fda-cli.yaml")

    init = sub.add_parser("init", help="create a starter suite without overwriting files")
    init.add_argument("directory", nargs="?", type=Path, default=Path("."), help="project folder")
    init.set_defaults(func=cmd_init)

    v = sub.add_parser("validate", help="validate suites and configuration without Fabric")
    v.add_argument("paths", nargs="*", help="suite files or folders")
    v.add_argument("--references", type=Path, help="check a local approval history file")
    v.add_argument("--reference-queries", type=Path, help="check a reviewed query catalog offline")
    with_config(v)
    v.set_defaults(func=cmd_validate)

    r = sub.add_parser(
        "run",
        help="evaluate a published agent and optionally compare runs",
        epilog="Built-in scoring uses the configured judge.endpoint and judge.model.",
    )
    r.add_argument("--agent", required=True, help="agent key in the configuration")
    r.add_argument("--env", required=True, help="environment key for the published agent")
    r.add_argument("--tags", nargs="*", help="select cases with any of these tags")
    r.add_argument("--severity", nargs="*", choices=["critical", "major", "minor"])
    r.add_argument("--mode", choices=["remote", "native"], default="remote", help=argparse.SUPPRESS)
    r.add_argument("--out", default="out", help="output directory (default: out)")
    r.add_argument("--baseline", help="compare with this results.json for this run only")
    r.add_argument("--references", type=Path, help="local approval history for numeric.reference")
    r.add_argument(
        "--reference-queries", type=Path, help="authorize selected reads from a reviewed catalog"
    )
    r.add_argument("--details", action="store_true", help="include answer excerpts in report.md")
    with_config(r)
    r.set_defaults(func=cmd_run)

    identities = sub.add_parser(
        "identities", help="compare identical questions and row visibility across identities"
    )
    with_env_file(identities)
    identities.set_defaults(func=cmd_identities)
    identity_commands = identities.add_subparsers(dest="identity_command", required=True)
    for action, description in (
        ("validate", "check a comparison plan and its suites offline"),
        ("run", "run the reviewed source control and questions under each identity"),
    ):
        command = identity_commands.add_parser(action, help=description)
        command.add_argument("plan", type=Path, help="reviewed identity comparison YAML")
        with_config(command)
        if action == "run":
            command.add_argument(
                "--out", type=Path, default=Path("out/identities"), help="new comparison directory"
            )
    replay = identity_commands.add_parser("report", help="render a saved comparison offline")
    replay.add_argument("results", type=Path, help="private comparison.json")
    replay.add_argument("--format", choices=["md", "junit"], default="md")
    replay.add_argument("--out", type=Path, help="new report file (default stdout)")

    cal = sub.add_parser(
        "calibrate",
        help="compare judges against labelled answers without Fabric",
        epilog="Uses judge.endpoint and judge.model independently of Fabric authentication.",
    )
    cal.add_argument("file", help="local YAML calibration set")
    with_config(cal)
    cal.add_argument("--out", default="out/calibration", help="calibration output directory")
    cal.set_defaults(func=cmd_calibrate)

    i = sub.add_parser("import", help="convert Microsoft's ground-truth CSV into a suite")
    i.add_argument("csv")
    i.add_argument("--agent", required=True)
    i.add_argument("--out")
    i.set_defaults(func=cmd_import)

    configure_benchmark(
        sub.add_parser("benchmark", help="draft, review, export and measure benchmark preparation")
    )

    rp = sub.add_parser("report", help="render Markdown or JUnit from saved results offline")
    rp.add_argument("results")
    rp.add_argument("--format", choices=["md", "junit"], default="md")
    rp.add_argument("--out")
    rp.add_argument("--details", action="store_true", help="include answer excerpts in Markdown")
    rp.set_defaults(func=cmd_report)

    b = sub.add_parser("baseline", help="save a local reference for future comparisons")
    with_env_file(b)
    bsub = b.add_subparsers(dest="baseline_command", required=True)
    bu = bsub.add_parser("update", help="save a reviewed run as the agent's local baseline")
    bu.add_argument("--from", dest="results_from", required=True, help="path to results.json")
    bu.add_argument("--dir", default="", help="baseline folder (default: from config)")
    with_config(bu)
    bu.set_defaults(func=cmd_baseline_update)

    # Keep previously recognised placeholders returning exit 2 without advertising them.
    s = sub.add_parser("suggest")
    s.add_argument("results")
    s.set_defaults(func=cmd_not_yet)

    e = sub.add_parser("export")
    e.add_argument("target", choices=["foundry"])
    e.add_argument("results")
    e.set_defaults(func=cmd_not_yet)
    return p


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        with _environment_file(getattr(args, "env_file", None)):
            code: int = args.func(args)
            return code
    except ConfigError as exc:
        _err(str(exc))
        return exit_codes.CONFIG_ERROR


if __name__ == "__main__":
    raise SystemExit(main())
