"""Convert Microsoft's ground-truth CSV (question, expected_answer) into a suite (R3)."""

from __future__ import annotations

import csv
import io
import re
import unicodedata
from pathlib import Path
from typing import Any

from ruamel.yaml import YAML
from ruamel.yaml.scalarstring import DoubleQuotedScalarString

REQUIRED_COLUMNS = ("question", "expected_answer")


def slugify(text: str, max_len: int = 48) -> str:
    ascii_text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_text.lower()).strip("-")
    return (slug[:max_len].rstrip("-")) or "case"


def csv_to_suite(csv_text: str, agent: str) -> dict[str, Any]:
    reader = csv.DictReader(io.StringIO(csv_text))
    missing = [c for c in REQUIRED_COLUMNS if c not in (reader.fieldnames or [])]
    if missing:
        raise ValueError(f"CSV is missing columns: {', '.join(missing)}")
    cases: list[dict[str, Any]] = []
    used: set[str] = set()
    for row in reader:
        question = (row["question"] or "").strip()
        expected = (row["expected_answer"] or "").strip()
        if not question:
            continue
        base = slugify(question)
        case_id, n = base, 2
        while case_id in used:
            case_id, n = f"{base}-{n}", n + 1
        used.add(case_id)
        cases.append(
            {
                "id": case_id,
                "question": DoubleQuotedScalarString(question),
                "expect": [{"llm_judge": {"expected_answer": DoubleQuotedScalarString(expected)}}],
            }
        )
    if not cases:
        raise ValueError("CSV has no rows with a question")
    return {"version": 1, "agent": agent, "cases": cases}


def write_suite(data: dict[str, Any], out: Path) -> None:
    yaml = YAML()
    yaml.indent(mapping=2, sequence=4, offset=2)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8") as fh:
        fh.write("# Imported from Microsoft's ground-truth CSV. Refine the assertions:\n")
        fh.write("# prefer numeric/contains over llm_judge wherever the answer is a figure.\n")
        yaml.dump(data, fh)
