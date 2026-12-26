"""R28. Replay local answers against a shared set of judges without a Fabric target."""

from __future__ import annotations

import json
import time
from dataclasses import asdict, replace
from pathlib import Path
from typing import Any

from fda_cli.assertions import EvalContext, evaluate
from fda_cli.config import JudgeConfig
from fda_cli.judge_usage import JudgeFailure, ModelUsage
from fda_cli.metrics import fingerprint, judge_hash, ratio
from fda_cli.reporters.summary import rate
from fda_cli.suite.calibration import CalibrationSet
from fda_cli.suite.models import ResolvedCase
from fda_cli.targets import AgentResponse

LABELS = ("pass", "fail", "unclear")


def summarise(
    records: list[dict[str, Any]], *, interrupted: tuple[ModelUsage, float] | None = None
) -> dict[str, Any]:
    matrix = {label: dict.fromkeys(LABELS, 0) for label in LABELS}
    usage = ModelUsage()
    seconds = 0.0
    if interrupted is not None:
        # A failed request incurs usage without contributing a verdict to the matrix.
        failed, seconds = interrupted
        usage.add(failed.calls, failed.tokens)
    for row in records:
        matrix[row["label"]][row["status"]] += 1
        details = row["details"]
        usage.add(details.get("judge_calls", 0), details.get("tokens"))
        seconds += details.get("elapsed_s", 0)
    positive, negative = matrix["pass"], matrix["fail"]
    good, bad = sum(positive.values()), sum(negative.values())
    decisive = good + bad
    return {
        "matrix": matrix,
        "processed": len(records),
        "human_pass": good,
        "human_fail": bad,
        "decisive": decisive,
        "agreement": ratio(positive["pass"] + negative["fail"], decisive),
        "coverage": ratio(decisive - positive["unclear"] - negative["unclear"], decisive),
        "false_acceptance_rate": ratio(negative["pass"], bad),
        "false_rejection_rate": ratio(positive["fail"], good),
        "judge_calls": usage.calls,
        "tokens": usage.tokens,
        "elapsed_s": round(seconds, 6),
    }


def render(result: dict[str, Any]) -> str:
    total = result["size"]
    state = "complete" if result["complete"] else "incomplete"
    lines = [f"# Judge calibration · {state} · {total} records", ""]
    if total < 20:
        lines += ["Warning: fewer than 20 records. Use for exploration only.", ""]
    for name, evidence in result["evaluators"].items():
        m = evidence["summary"]
        lines.extend(
            [
                f"## {name} · {m['processed']}/{total} processed",
                "",
                "| Human / judge | pass | fail | unclear |",
                "| --- | --- | --- | --- |",
            ]
        )
        for label, row in m["matrix"].items():
            lines.append(f"| {label} | {row['pass']} | {row['fail']} | {row['unclear']} |")
        lines.extend(
            [
                "",
                f"- Agreement {rate(m['agreement'])} · coverage {rate(m['coverage'])} "
                f"({m['decisive']} decisive labels)",
                f"- False accepts {rate(m['false_acceptance_rate'])} "
                f"({m['matrix']['fail']['pass']}/{m['human_fail']})",
                f"- False rejects {rate(m['false_rejection_rate'])} "
                f"({m['matrix']['pass']['fail']}/{m['human_pass']})",
                f"- {m['judge_calls']} judge calls · "
                f"{m['tokens'] if m['tokens'] is not None else 'n/a'} tokens · "
                f"{m['elapsed_s']:.2f} s",
                "",
            ]
        )
        if not m["human_fail"] or not m["human_pass"]:
            lines += ["Warning: missing pass or fail labels. Some rates are unavailable.", ""]
    return "\n".join(lines)


async def calibrate(
    dataset: CalibrationSet,
    cases: list[ResolvedCase],
    ctx: EvalContext,
    config: JudgeConfig,
    out: Path,
) -> None:
    entries: dict[str, Any] = {}
    for spec in dataset.evaluators:
        scorer = ctx.scorers.get(spec.name)
        entries[spec.name] = {
            "settings": spec.model_dump(exclude_none=True),
            "adapter": scorer.settings if scorer else {"adapter": "llm_judge"},
            "records": [],
        }
    result: dict[str, Any] = {
        "version": 1,
        "complete": False,
        "size": len(dataset.cases),
        "dataset_hash": fingerprint(
            [
                dataset.criterion,
                sorted([r.model_dump() for r in dataset.cases], key=lambda r: r["id"]),
            ]
        ),
        "judge_hash": judge_hash(ctx, config, cases),
        "model": config.model,
        "protocol": config.protocol,
        "temperature": config.temperature,
        "json_mode": config.json_mode,
        "evaluators": entries,
    }
    out.mkdir(parents=True, exist_ok=True)
    interrupted: dict[str, tuple[ModelUsage, float]] = {}
    try:
        for record, case in zip(dataset.cases, cases, strict=True):
            record_ctx = replace(ctx, factual_rates={})
            for spec, assertion in zip(dataset.evaluators, case.expect, strict=True):
                record_ctx.usage = ModelUsage()
                started = time.perf_counter()
                try:
                    [verdict] = await evaluate(
                        replace(case, expect=(assertion,)),
                        AgentResponse(record.answer, 0),
                        record_ctx,
                    )
                except JudgeFailure:
                    interrupted[spec.name] = (record_ctx.usage, time.perf_counter() - started)
                    raise
                finally:
                    ctx.usage.add(record_ctx.usage.calls, record_ctx.usage.tokens)
                entries[spec.name]["records"].append(
                    {"id": record.id, "label": record.label, **asdict(verdict)}
                )
        result["complete"] = True
    finally:
        for name, entry in entries.items():
            entry["summary"] = summarise(entry["records"], interrupted=interrupted.get(name))
        result["usage"] = asdict(ctx.usage)
        report = render(result)
        (out / "calibration.json").write_text(
            json.dumps(result, ensure_ascii=False, indent=2) + "\n", "utf8"
        )
        (out / "calibration.md").write_text(report, "utf8")
        print(report)
