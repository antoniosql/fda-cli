"""Regenerate schema/suite.v1.json from the pydantic models. Run after changing suite/models.py."""

from __future__ import annotations

import json
from pathlib import Path

from fda_cli.suite.calibration import CalibrationSet
from fda_cli.suite.models import Suite

ROOT = Path(__file__).resolve().parents[1]


def write_schema(model: type[Suite] | type[CalibrationSet], name: str) -> None:
    schema = model.model_json_schema()
    schema["$schema"] = "https://json-schema.org/draft/2020-12/schema"
    schema["title"] = f"fda-cli {name} v1"
    out = ROOT / "schema" / f"{name}.v1.json"
    out.parent.mkdir(exist_ok=True)
    text = json.dumps(schema, indent=2, ensure_ascii=False) + "\n"
    out.write_text(text, encoding="utf-8", newline="\n")  # LF on Windows too
    print(f"wrote {out}")


if __name__ == "__main__":
    write_schema(Suite, "suite")
    write_schema(CalibrationSet, "calibration")
