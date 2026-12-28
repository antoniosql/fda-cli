"""Identity comparison output using only public positions, case IDs and fixed labels."""

from __future__ import annotations

import xml.etree.ElementTree as ET
from collections.abc import Iterator

from fda_cli.identity_comparison import ACCEPTED, AGREED, Comparison


def _label(code: str) -> str:
    labels = {
        "expected_same": "same value as expected",
        "expected_difference": "different values as expected",
        "unexpected_same": "same value where a difference was expected",
        "unexpected_difference": "different values where equality was expected",
        "profile_checks": "profile checks passed",
        "incompatible": "incompatible quantities or units",
    }
    return labels.get(code, code.replace("_", " "))


def _rows(report: Comparison) -> Iterator[tuple[str, str, str, bool]]:
    for i, profile in enumerate(report.profiles, 1):
        name = f"Profile {i}"
        yield name, "Source control", profile.control, profile.control == "match"
        for case, outcome in profile.cases.items():
            yield name, case, outcome, outcome in ACCEPTED
        if profile.gate_passed is False:
            yield name, "Thresholds", "failed", False
    for pair in report.pairs:
        yield f"{pair.left} vs {pair.right}", pair.case, pair.relation, pair.relation in AGREED


def summary(report: Comparison) -> str:
    checks = [outcome for profile in report.profiles for outcome in profile.cases.values()]
    passed = sum(outcome in ACCEPTED for outcome in checks)
    controls = sum(p.control == "match" for p in report.profiles)
    pairs = sum(p.relation in AGREED for p in report.pairs)
    summary = (
        f"Identity comparison · {_label(report.decision).upper()}\n"
        f"Source controls {controls}/{len(report.profiles)} matched · "
        f"questions {report.asked}/{report.planned} asked\n"
        f"Profile cases {passed}/{len(checks)} passed · "
        f"case pairs {pairs}/{len(report.pairs)} met expectations"
    )
    hints = {
        "authentication_error": "Check the selected credentials and confirm distinct accounts.",
        "control_error": "Check source read access, the adapter and the unfiltered count.",
        "control_mismatch": "Verify source visibility and the snapshot before testing the agent.",
        "insufficient_budget": "Increase run.max_questions to cover all profiles.",
        "target_error": "Check agent access and inspect the private attempt files.",
    }
    hint = hints.get(report.decision)
    return summary + ("\n" + hint if hint else "")


def render(report: Comparison, fmt: str) -> str:
    if fmt == "junit":
        return _junit(report)
    lines = [summary(report)]
    if fmt == "md":
        lines = [
            "# " + lines[0].replace("\n", "\n\n"),
            "",
            "| Profile | Check | Result |",
            "| --- | --- | --- |",
        ]
    for name, check, status, _ in _rows(report):
        row = (name, check, _label(status))
        lines.append("| " + " | ".join(row) + " |" if fmt == "md" else " · ".join(row))
    return "\n".join(lines) + "\n"


def _junit(report: Comparison) -> str:
    suite = ET.Element("testsuite", name="fda-cli.identities")
    for name, check, status, ok in _rows(report):
        case = ET.SubElement(suite, "testcase", classname=name, name=check)
        if not ok:
            tag = "failure"
            if status in ("error", "target_error"):
                tag = "error"
            elif status == "not_run":
                tag = "skipped"
            ET.SubElement(case, tag, message=_label(status))
    if (
        report.exit_code != 0
        and suite.find("testcase/failure") is None
        and suite.find("testcase/error") is None
    ):
        case = ET.SubElement(suite, "testcase", classname="Comparison", name="Decision")
        ET.SubElement(
            case, "error" if report.exit_code == 3 else "failure", message=_label(report.decision)
        )
    suite.set("tests", str(len(suite)))
    for tag in ("failure", "error", "skipped"):
        suite.set(
            "skipped" if tag == "skipped" else tag + "s", str(len(suite.findall("testcase/" + tag)))
        )
    ET.indent(suite)
    return ET.tostring(suite, encoding="unicode", xml_declaration=True) + "\n"
