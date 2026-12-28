"""JUnit XML for test result viewers (R15). Always omit private evidence."""

from __future__ import annotations

import math
import xml.etree.ElementTree as ET
from pathlib import Path

from fda_cli.consistency import conflicts
from fda_cli.performance import latencies
from fda_cli.reporters.summary import check_summary, diagnostics
from fda_cli.results import RunResult

SKIPPED = ("skipped", "not_run", "unclear", "incomplete")


def render(result: RunResult) -> str:
    suite = ET.Element(
        "testsuite",
        name="fda-cli.profile" if result.meta.access else f"fda-cli.{result.meta.agent}",
        tests=str(len(result.cases)),
        failures=str(result.count("fail")),
        errors=str(result.count("error")),
        skipped=str(sum(result.count(status) for status in SKIPPED)),
    )
    metrics = result.metrics
    latency = metrics["latency"]
    stats = {
        k: latency[k]
        for k in (
            "count",
            "missing",
            "mean_s",
            "median_s",
            "p90_s",
            "p95_s",
            "p99_s",
            "stddev_s",
            "cv",
        )
    }
    if result.gate and result.gate.latency:
        comparison = result.gate.latency
        stats.update(
            compared_cases=comparison["compared_cases"],
            comparable_p95_s=comparison["p95_s"],
            baseline_p95_s=comparison["baseline_p95_s"],
            regression_pct=comparison["regression_pct"],
        )
    properties = ET.SubElement(suite, "properties")
    for key, value in stats.items():
        if value is not None:
            ET.SubElement(properties, "property", name=f"latency.{key}", value=str(value))
    for group in ("tasks", "conversations", "query_checks"):
        for key, value in metrics.get(group, {}).items():
            if value is not None:
                ET.SubElement(properties, "property", name=f"{group}.{key}", value=str(value))
    peers: dict[tuple[str, str], list[str]] = {}
    if "consistency" in metrics:
        for group in metrics["consistency"]["groups"]:
            for name, ids in conflicts(group).items():
                peers[group["agent"], name] = ids
    for c in result.cases:
        tc = ET.SubElement(
            suite,
            "testcase",
            classname="profile" if result.meta.access else Path(c.suite_file).stem,
            name=c.id,
        )
        elapsed = sum(latencies(c.attempts))
        if math.isfinite(elapsed):
            tc.set("time", f"{elapsed:.3f}")
        labels = diagnostics(c)
        if any(ref.frozen_at for ref in c.references.values()):
            labels.append("frozen")
        checks = c.metrics.get("query_checks")
        if labels or c.consistency or checks:
            properties = ET.SubElement(tc, "properties")
            if checks:
                for key, value in checks.items():
                    ET.SubElement(
                        properties, "property", name=f"query_checks.{key}", value=str(value)
                    )
            if labels:
                ET.SubElement(properties, "property", name="diagnostics", value=", ".join(labels))
            if c.consistency:
                for key in ("group", "language"):
                    ET.SubElement(
                        properties, "property", name=f"consistency.{key}", value=c.consistency[key]
                    )
                if others := peers.get((c.agent, c.id)):
                    ET.SubElement(
                        properties,
                        "property",
                        name="consistency.disagrees_with",
                        value=", ".join(others),
                    )
        if c.status == "fail":
            ET.SubElement(tc, "failure", message=check_summary(c)[:500] or "assertion failed")
        elif c.status == "error":
            ET.SubElement(tc, "error", message="target error")
        elif c.status in SKIPPED:
            reason: str = c.status
            if c.status == "incomplete":
                reason += f" ({len(c.attempts)}/{c.repeat} attempts)"
            ET.SubElement(tc, "skipped", message=reason)
    ET.indent(suite)
    return ET.tostring(suite, encoding="unicode", xml_declaration=True) + "\n"
