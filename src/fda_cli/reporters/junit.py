"""JUnit XML for test result viewers (R15). Always omit private evidence."""

from __future__ import annotations

import xml.etree.ElementTree as ET
from pathlib import Path

from fda_cli.consistency import conflicts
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
    peers: dict[tuple[str, str], list[str]] = {}
    if any(c.consistency for c in result.cases):
        for group in result.metrics["consistency"]["groups"]:
            for name, ids in conflicts(group).items():
                peers[group["agent"], name] = ids
    for c in result.cases:
        latencies = [a.latency_s for a in c.attempts if a.latency_s is not None]
        tc = ET.SubElement(
            suite,
            "testcase",
            classname="profile" if result.meta.access else Path(c.suite_file).stem,
            name=c.id,
            time=f"{sum(latencies):.3f}",
        )
        labels = diagnostics(c)
        if any(ref.frozen_at for ref in c.references.values()):
            labels.append("frozen")
        if labels or c.consistency:
            properties = ET.SubElement(tc, "properties")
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
