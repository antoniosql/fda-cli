"""Prepare local benchmarks without running an agent (R41)."""

from __future__ import annotations

import argparse
import asyncio
import io
import json
import os
import sys
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import TypeVar

from pydantic import TypeAdapter, ValidationError
from ruamel.yaml import YAML
from ruamel.yaml.error import YAMLError

from fda_cli import exit_codes
from fda_cli.config import DEFAULT_CONFIG_FILE, Config, ConfigError, load_config
from fda_cli.judge_usage import JudgeFailure
from fda_cli.suite.benchmark import Candidate, Draft, Material, ProposedNumeric, Request
from fda_cli.suite.groups import group_error
from fda_cli.suite.loader import Problem, _format_error, _line_of
from fda_cli.suite.models import ConsistencySpec, LanguageTag, StrictModel, Suite, resolve

T = TypeVar("T", bound=StrictModel)


def _read(path: Path, model: type[T]) -> T:
    try:
        raw = YAML(typ="rt").load(path.read_text(encoding="utf-8-sig"))
        return model.model_validate(raw)
    except ValidationError as exc:
        problems = [
            str(Problem(str(path), _line_of(raw, e["loc"]) or 1, _format_error(dict(e))))
            for e in exc.errors()
        ]
        raise ConfigError("\n".join(problems)) from None
    except (OSError, UnicodeError):
        raise ConfigError(f"cannot read benchmark file {path}") from None
    except (YAMLError, ValueError, OverflowError) as exc:
        line = getattr(getattr(exc, "problem_mark", None), "line", 0) + 1
        raise ConfigError(f"{path}:{line}: invalid benchmark YAML") from None


def _yaml(model: StrictModel, *, exclude_unset: bool = False) -> str:
    stream = io.StringIO()
    yaml = YAML()
    yaml.indent(mapping=2, sequence=4, offset=2)
    data = model.model_dump(mode="json", exclude_none=True, exclude_unset=exclude_unset)
    yaml.dump(data, stream)
    return stream.getvalue()


def _create(path: Path, text: str) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "x", encoding="utf-8", opener=lambda p, f: os.open(p, f, 0o600)) as stream:
            stream.write(text)
    except FileExistsError:
        raise ConfigError(f"refusing to overwrite {path}") from None
    except OSError:
        raise ConfigError(f"cannot create {path}") from None


def _questions(request: Request) -> tuple[str, str]:
    scope = request.scope
    subject = str(scope.metric)
    if scope.period:
        subject += f" for {scope.period}"
    if scope.unit:
        subject += f" in {scope.unit}"
    if scope.filters:
        subject += f" filtered by {', '.join(scope.filters)}"
    if request.revision:
        subject += f" ({request.revision})"
    primary = f"What was {subject}?"
    alternative = f"How much was {subject}?"
    question = request.question or primary
    if question.strip().casefold() == alternative.casefold():
        alternative = primary
    return question, alternative


async def _draft(material: Material, cfg: Config | None) -> Draft:
    candidates = []
    for request in material.requests:
        question, alternative = _questions(request)
        if cfg is not None:
            from fda_cli.judges.paraphrase import paraphrase

            alternative = await paraphrase(
                cfg, question=question, definition=request.definition or ""
            )
        for suffix, wording in (("", question), ("-alt", alternative)):
            candidates.append(
                Candidate(
                    id=request.id + suffix,
                    question=wording,
                    definition=request.definition,
                    revision=request.revision,
                    numeric=ProposedNumeric(scope=request.scope),
                )
            )
    return Draft(
        draft_version=1, agent=material.agent, evidence=material.evidence, candidates=candidates
    )


def _cmd_draft(args: argparse.Namespace) -> int:
    material = _read(args.file, Material)
    if args.out.exists():
        raise ConfigError(f"refusing to overwrite {args.out}")
    requests, rows = len(material.requests), len(material.evidence)
    print(
        f"Reading {args.file} ({requests} request{'s' if requests != 1 else ''}, "
        f"{rows} report row{'s' if rows != 1 else ''})"
    )
    cfg = None
    if args.use_model:
        cfg = load_config(args.config)
        print("Sending questions and KPI definitions to the configured model for paraphrasing.")
    try:
        draft = asyncio.run(_draft(material, cfg))
    except JudgeFailure as exc:
        print(f"fda-cli: {exc}", file=sys.stderr)
        return exit_codes.INFRA_ERROR
    _create(args.out, _yaml(draft))
    print(f"Wrote {len(draft.candidates)} pending cases to private draft {args.out}")
    return exit_codes.OK


def _reviewed(path: Path) -> Draft:
    draft = _read(path, Draft)
    candidates = []
    for candidate in draft.candidates:
        if candidate.state == "approved" and (
            draft.evidence_gap(candidate) or candidate.approval != draft.approval_key(candidate)
        ):
            print(f"{candidate.id} needs fresh approval", file=sys.stderr)
            candidate = candidate.model_copy(update={"state": "pending", "approval": None})
        candidates.append(candidate)
    return draft.model_copy(update={"candidates": candidates})


def _save_review(path: Path, draft: Draft) -> None:
    temporary = None
    try:
        with NamedTemporaryFile("w", dir=path.parent, encoding="utf-8", delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(_yaml(draft))
        temporary.replace(path)
    except OSError:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
        raise ConfigError(f"cannot update private draft {path}") from None


def _show(draft: Draft, candidate: Candidate) -> None:
    print(f"\n{candidate.id} [{candidate.state}] {candidate.question}")
    if candidate.definition:
        print(f"  KPI: {candidate.definition}")
    if candidate.revision:
        print(f"  Revision: {candidate.revision}")
    print(f"  Numeric: {candidate.numeric.model_dump_json(exclude_none=True)}")
    for row in draft.supporting_rows(candidate):
        print(f"  Expected: {row.value} from {row.source}")
    if gap := draft.evidence_gap(candidate):
        print(f"  Blocked: {gap}")


def _cmd_review(args: argparse.Namespace) -> int:
    draft = _reviewed(args.file)
    selected = args.approve or args.reject or args.defer
    if selected is None:
        for candidate in draft.candidates:
            _show(draft, candidate)
        return exit_codes.OK
    for index, candidate in enumerate(draft.candidates):
        if candidate.id != selected:
            continue
        if args.approve and (gap := draft.evidence_gap(candidate)):
            raise ConfigError(f"cannot approve {selected} with {gap}")
        state = "approved" if args.approve else "rejected" if args.reject else "deferred"
        approval = draft.approval_key(candidate) if args.approve else None
        updated = candidate.model_copy(update={"state": state, "approval": approval})
        candidates = draft.candidates.copy()
        candidates[index] = updated
        _save_review(args.file, draft.model_copy(update={"candidates": candidates}))
        print(f"{selected} {state}")
        return exit_codes.OK
    raise ConfigError(f"unknown benchmark case id {selected}")


def _approved_paraphrases(draft: Draft, language: str) -> dict[str, ConsistencySpec]:
    try:
        TypeAdapter(LanguageTag).validate_python(language)
    except ValidationError:
        raise ConfigError(
            "--group-paraphrases requires a language tag such as en or es-ES"
        ) from None

    groups: dict[str, ConsistencySpec] = {}
    # Pair before filtering approvals so a lone alternate cannot be mistaken
    # for the original of another request whose ID ends in -alt-alt.
    remaining = {c.id: c for c in draft.candidates}
    for key in sorted(remaining, key=len):
        if key not in remaining:
            continue
        original = remaining[key]
        alternate = remaining.pop(f"{key}-alt", None)
        if not alternate or original.state != "approved" or alternate.state != "approved":
            continue
        if original.revision != alternate.revision:
            raise ConfigError(f"cannot group {key} and {alternate.id} with different revisions")
        groups[key] = groups[alternate.id] = ConsistencySpec(group=key, language=language)
    return groups


def _cmd_export(args: argparse.Namespace) -> int:
    draft = _reviewed(args.file)
    language = args.group_paraphrases
    groups = _approved_paraphrases(draft, language) if language is not None else {}
    cases = []
    for candidate in draft.candidates:
        if candidate.state != "approved":
            continue
        numeric = candidate.numeric.model_dump(exclude_none=True)
        numeric["value"] = draft.supporting_rows(candidate)[0].value
        case: dict[str, object] = {
            "id": candidate.id,
            "question": candidate.question,
            "expect": [{"numeric": numeric}],
        }
        if candidate.id in groups:
            case["consistency"] = groups[candidate.id]
        cases.append(case)
    if not cases:
        raise ConfigError("no approved cases with verified evidence")
    try:
        suite = Suite.model_validate({"version": 1, "agent": draft.agent, "cases": cases})
        if groups:
            resolved = {c.id: c for c in resolve(suite, str(args.out))}
            for key, metadata in groups.items():
                if key == metadata.group:
                    error = group_error([resolved[key], resolved[f"{key}-alt"]])
                    if error:
                        raise ConfigError(f"cannot group {key} and {key}-alt. {error}")
        text = _yaml(suite, exclude_unset=True)
        if Suite.model_validate(YAML(typ="rt").load(text)) != suite:
            raise ConfigError("export would change the reviewed cases")
    except (YAMLError, ValueError, OverflowError):
        raise ConfigError("cannot export a valid suite from the reviewed cases") from None
    _create(args.out, text)
    print(f"Exported {len(cases)} approved case{'s' if len(cases) != 1 else ''} to {args.out}")
    return exit_codes.OK


def _cmd_time(args: argparse.Namespace) -> int:
    from fda_cli.benchmark_timer import run_timer

    return run_timer(args.out)


def _cmd_pilot(args: argparse.Namespace) -> int:
    from fda_cli.benchmark_pilot import measure
    from fda_cli.reporters.benchmark_pilot import render, summary
    from fda_cli.suite.benchmark_pilot import load_pilot

    result = measure(load_pilot(args.file))
    payload = json.dumps(result, indent=2, allow_nan=False) + "\n"
    report = render(result)
    try:
        args.out.mkdir(mode=0o700, parents=True, exist_ok=False)
        _create(args.out / "pilot.json", payload)
        _create(args.out / "pilot.md", report)
    except (OSError, ConfigError):
        raise ConfigError("cannot save pilot reports, choose a new output directory") from None
    print(summary(result))
    return exit_codes.OK


def configure_benchmark(parser: argparse.ArgumentParser) -> None:
    commands = parser.add_subparsers(dest="benchmark_command", required=True)
    draft = commands.add_parser("draft", help="prepare a private review file from local YAML")
    draft.add_argument("file", type=Path, help="KPI requests and independent report evidence")
    draft.add_argument("--out", type=Path, required=True, help="new private draft")
    draft.add_argument(
        "--use-model", action="store_true", help="send questions and definitions to the judge model"
    )
    draft.add_argument(
        "--config", type=Path, default=DEFAULT_CONFIG_FILE, help="model configuration"
    )
    draft.add_argument("--env-file", type=Path, default=argparse.SUPPRESS)
    draft.set_defaults(func=_cmd_draft)

    review = commands.add_parser("review", help="inspect private evidence or record one decision")
    review.add_argument("file", type=Path, help="private draft")
    action = review.add_mutually_exclusive_group()
    action.add_argument(
        "--approve", metavar="ID", help="confirm you verified this question, check and answer"
    )
    action.add_argument("--reject", metavar="ID", help="reject this candidate")
    action.add_argument("--defer", metavar="ID", help="set this candidate aside for later review")
    review.set_defaults(func=_cmd_review)

    export = commands.add_parser(
        "export", help="write only verified, approved cases to a new suite"
    )
    export.add_argument("file", type=Path, help="private draft")
    export.add_argument("--out", type=Path, required=True, help="new suite YAML")
    export.add_argument(
        "--group-paraphrases",
        metavar="LANGUAGE",
        help="confirm approved ID and ID-alt pairs are equivalent in this language (e.g. en)",
    )
    export.set_defaults(func=_cmd_export)

    timer = commands.add_parser(
        "time",
        help="time one manual or assisted session by activity",
        description="Switch activities interactively. Use pause, finish or cancel at any time.",
    )
    timer.add_argument("--out", type=Path, required=True, help="new minutes YAML file")
    timer.set_defaults(func=_cmd_time)

    pilot = commands.add_parser(
        "pilot",
        help="compare manual and assisted preparation offline",
        description="Audit both sets of fixed numeric checks against one independent control.",
    )
    pilot.add_argument("file", type=Path, metavar="PLAN", help="paired pilot plan in YAML")
    pilot.add_argument(
        "--out", type=Path, required=True, help="new directory for pilot.json and pilot.md"
    )
    pilot.set_defaults(func=_cmd_pilot)
