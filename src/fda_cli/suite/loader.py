"""Load and validate suite files, reporting file, line and key for every problem (R1)."""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from pydantic import ValidationError
from ruamel.yaml import YAML
from ruamel.yaml.comments import CommentedMap, CommentedSeq
from ruamel.yaml.error import YAMLError

from fda_cli.suite.groups import group_errors
from fda_cli.suite.models import ResolvedCase, Severity, Suite, resolve

SUITE_GLOBS = ("*.yaml", "*.yml")


@dataclass(frozen=True)
class Problem:
    file: str
    line: int | None
    message: str

    def __str__(self) -> str:
        where = f"{self.file}:{self.line}" if self.line else self.file
        return f"{where}: {self.message}"


@dataclass
class LoadResult:
    cases: list[ResolvedCase] = field(default_factory=list)
    problems: list[Problem] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.problems


def discover(paths: Iterable[Path]) -> list[Path]:
    files: list[Path] = []
    for p in paths:
        if p.is_dir():
            for pattern in SUITE_GLOBS:
                files.extend(sorted(p.rglob(pattern)))
        else:
            files.append(p)
    return sorted(dict.fromkeys(files))


def _line_of(node: Any, loc: Sequence[int | str]) -> int | None:
    """Walk the ruamel tree following a pydantic error location and return a 1-based line."""
    line: int | None = None
    cur = node
    for part in loc:
        if isinstance(cur, CommentedMap) and part in cur:
            # A YAML merge may inherit a value without a key at this location.
            if cur.lc.data and part in cur.lc.data:
                line = cur.lc.key(part)[0] + 1
            cur = cur[part]
        elif isinstance(cur, CommentedSeq) and isinstance(part, int) and part < len(cur):
            line = cur.lc.item(part)[0] + 1
            cur = cur[part]
        else:
            break
    return line


def _format_error(err: dict[str, Any]) -> str:
    loc = ".".join(str(p) for p in err["loc"])
    if err["type"] == "extra_forbidden":
        return f"unknown key '{err['loc'][-1]}' at {loc}"
    return f"{loc}: {err['msg']}"


def _suite_timestamp(constructor: Any, node: Any) -> object:
    try:
        return constructor.construct_yaml_timestamp(node)
    except (ValueError, OverflowError):
        # An impossible bare YAML date would abort the entire load before field
        # locations are available. Let Pydantic reject it at its original key.
        return object()


def load_file(path: Path, *, strict: bool | None = None) -> tuple[Suite | None, Any, list[Problem]]:
    yaml = YAML(typ="rt")
    yaml.constructor.yaml_constructors = {
        **yaml.constructor.yaml_constructors,
        "tag:yaml.org,2002:timestamp": _suite_timestamp,
    }
    try:
        raw = yaml.load(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError):
        return None, None, [Problem(str(path), None, "cannot read UTF-8 suite file")]
    except (YAMLError, ValueError, OverflowError) as exc:
        line = getattr(getattr(exc, "problem_mark", None), "line", None)
        message = "invalid suite YAML. Check indentation and syntax."
        return None, None, [Problem(str(path), line + 1 if line is not None else None, message)]
    try:
        return Suite.model_validate(raw, strict=strict), raw, []
    except ValidationError as exc:
        problems = [
            Problem(str(path), _line_of(raw, e["loc"]), _format_error(dict(e)))
            for e in exc.errors()
        ]
        return None, raw, problems


def load_suites(
    paths: Iterable[Path],
    *,
    agent: str | None = None,
    tags: Sequence[str] = (),
    severities: Sequence[Severity] = (),
    strict: bool | None = None,
) -> LoadResult:
    """Load every suite under `paths`, validate it and apply filters (R1, R2)."""
    result = LoadResult()
    seen: dict[tuple[str, str], str] = {}
    groups: dict[tuple[str, str], list[ResolvedCase]] = {}
    locations: dict[tuple[str, str], tuple[int, int | None]] = {}
    for f in discover(paths):
        suite, raw, problems = load_file(f, strict=strict)
        result.problems.extend(problems)
        if suite is None:
            continue
        for i, case in enumerate(resolve(suite, str(f))):
            key = (case.agent, case.id)
            if key in seen:
                line = _line_of(raw, ["cases", i, "id"])
                result.problems.append(
                    Problem(str(f), line, f"duplicate case id '{case.id}' (first in {seen[key]})")
                )
                continue
            seen[key] = str(f)
            if case.consistency:
                groups.setdefault((case.agent, case.consistency.group), []).append(case)
                locations[key] = i, _line_of(raw, ["cases", i, "consistency"])
            if agent and case.agent != agent:
                continue
            if tags and not set(tags) & set(case.tags):
                continue
            if severities and case.severity not in severities:
                continue
            result.cases.append(case)
    # Validate all declared members. Filters can select a single valid variant.
    for members in groups.values():
        for index, message in group_errors(members):
            member = members[index]
            i, line = locations[member.agent, member.id]
            result.problems.append(
                Problem(member.suite_file, line, f"cases.{i}.consistency: {message}")
            )
    return result
