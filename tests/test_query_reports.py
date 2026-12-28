"""Counts and privacy for generated-query verdicts in saved and shared reports."""

import json
import xml.etree.ElementTree as ET
from dataclasses import replace

import pytest

from fda_cli.cli import main
from fda_cli.metrics import case_hash, fingerprint
from fda_cli.reporters import junit, markdown
from fda_cli.reporters.summary import metrics_summary
from fda_cli.results import (
    Attempt,
    CaseResult,
    GateOutcome,
    JsonlWriter,
    RunMeta,
    RunResult,
    VerdictRecord,
)


def _result():
    success = VerdictRecord("query_contains", "pass", details={"query_count": 3})
    skipped = VerdictRecord("query_contains", "skipped")
    failure = VerdictRecord(
        "query_not_contains",
        "fail",
        details={"reason_code": "forbidden_fragment", "query_count": 1},
    )
    answer = VerdictRecord("numeric", "pass")
    mixed = CaseResult(
        "mixed",
        "sales",
        "suite.yaml",
        "Orders?",
        "major",
        [],
        "all",
        "pass",
        attempts=[
            Attempt("pass", verdicts=[answer, success], answer="FINAL response"),
            Attempt("pass", verdicts=[answer, skipped]),
        ],
        repeat=2,
        query_checks=1,
    )
    blocked = replace(
        mixed,
        id="blocked",
        status="fail",
        repeat=1,
        query_checks=2,
        attempts=[Attempt("fail", verdicts=[success, failure])],
        metrics={},
    )
    omitted = replace(
        mixed,
        id="omitted",
        status="skipped",
        repeat=1,
        attempts=[Attempt("skipped", verdicts=[skipped])],
        metrics={},
    )
    plain = replace(
        mixed,
        id="plain",
        repeat=1,
        query_checks=0,
        attempts=[Attempt("pass", verdicts=[answer])],
        metrics={},
    )
    return RunResult(
        RunMeta("sales", "test", "remote", "start"),
        [mixed, blocked, omitted, plain],
        gate=GateOutcome(False, reasons=["saved gate decision"]),
    )


def test_query_counts_on_disk(tmp_path):
    # R11 scenario: Private coverage and replay
    result = _result()
    path = tmp_path / "results.json"
    result.write(path)
    stream = JsonlWriter(tmp_path / "results.jsonl")
    try:
        for case in result.cases:
            stream.write(case)
    finally:
        stream.close()
    data = json.loads(path.read_text("utf8"))
    lines = (tmp_path / "results.jsonl").read_text("utf8").splitlines()
    assert [json.loads(row) for row in lines] == data["cases"]
    assert data["metrics"]["query_checks"] == {
        "evaluated": 3,
        "passed": 2,
        "failed": 1,
        "skipped": 2,
    }
    mixed, blocked, omitted, plain = data["cases"]
    assert mixed["metrics"]["query_checks"] == {
        "evaluated": 1,
        "passed": 1,
        "failed": 0,
        "skipped": 1,
    }
    assert blocked["query_checks"] == 2 and blocked["metrics"]["query_checks"]["failed"] == 1
    assert omitted["metrics"]["query_checks"]["evaluated"] == 0
    assert "query_checks" not in plain["metrics"]
    assert RunResult.read(path) == result


def _properties(element):
    return {
        p.get("name"): p.get("value")
        for p in element.findall("properties/property")
        if p.get("name").startswith("query_checks.")
    }


def test_report_coverage_even_when_other_checks_pass():
    # R11 scenario: Private coverage and replay
    result = _result()
    md = markdown.render(result, result.gate)
    for text in ("\n".join(metrics_summary(result)), md):
        assert "Query checks · 3 evaluated · 2 passed · 1 failed · 2 skipped" in text
        assert "Query checks skipped for mixed, omitted" in text
        assert "FINAL response" not in text
    assert "Query checks · 1 evaluated · 1 passed · 0 failed · 1 skipped" in md
    suite = ET.fromstring(junit.render(result))
    assert suite.get("failures") == "1" and suite.get("skipped") == "1"
    assert _properties(suite) == {
        "query_checks.evaluated": "3",
        "query_checks.passed": "2",
        "query_checks.failed": "1",
        "query_checks.skipped": "2",
    }
    mixed, blocked, omitted, plain = suite.findall("testcase")
    assert _properties(mixed)["query_checks.skipped"] == "1"
    assert mixed.find("failure") is mixed.find("skipped") is None
    assert blocked.find("failure") is not None
    assert omitted.find("skipped") is not None
    assert not _properties(plain)


@pytest.mark.parametrize("version", [1, 2])
def test_legacy_replay_uses_verdicts_and_suppresses_raw_reasons(version, tmp_path):
    # R11 scenario: Private coverage and replay
    data = _result().to_dict()
    data["meta"]["schema_version"] = version
    data["metrics"]["query_checks"]["passed"] = "PRIVATE unsafe summary"
    for case in data["cases"]:
        del case["query_checks"]
        case["metrics"]["query_checks"] = {"query": "PRIVATE SQL"}
    case = data["cases"][1]
    legacy = case["attempts"][0]["verdicts"][1]
    legacy["reason"] = "present: ['PRIVATE fragment']"
    legacy["details"] = {
        "reason_code": "PRIVATE code",
        "query_count": "PRIVATE",
        "metric_id": "PRIVATE metadata",
        "query": "PRIVATE SQL",
    }
    path = tmp_path / "legacy.json"
    path.write_text(json.dumps(data), "utf8")
    replay = RunResult.read(path)
    assert replay.cases[0].query_checks == 0
    assert replay.metrics["query_checks"]["passed"] == 2
    assert "PRIVATE" not in json.dumps(replay.to_dict()) + repr(metrics_summary(replay))
    assert "query_checks" not in replay.cases[-1].metrics
    for fmt in ("md", "junit"):
        out = tmp_path / fmt
        assert main(["report", str(path), "--format", fmt, "--details", "--out", str(out)]) == 0
        rendered = out.read_text("utf8")
        assert "PRIVATE" not in rendered
        if fmt == "md":
            assert "FINAL response" in rendered
            assert "saved gate decision" in rendered and "Thresholds **FAILED**" in rendered
            assert "Query checks skipped for mixed, omitted" in rendered
        else:
            assert "FINAL response" not in rendered
            assert _properties(ET.fromstring(rendered))["query_checks.failed"] == "1"


@pytest.mark.parametrize("invalid", [False, True, -1, 0.1, "PRIVATE", None])
def test_invalid_declared_count_rejected(invalid):
    # R11 scenario: Private coverage and replay
    data = _result().to_dict()
    data["cases"][0]["query_checks"] = invalid
    with pytest.raises(ValueError, match="invalid query check count"):
        RunResult.from_dict(data)


@pytest.mark.parametrize(
    ("field", "invalid"),
    [
        ("details", None),
        ("details", "PRIVATE"),
        ("details", ["PRIVATE"]),
        ("status", "PRIVATE status"),
        ("status", ["PRIVATE"]),
    ],
)
def test_invalid_query_verdict_never_reaches_reports(field, invalid, tmp_path, capsys):
    # R11 scenario: Private coverage and replay
    data = _result().to_dict()
    data["cases"][0]["attempts"][0]["verdicts"][1][field] = invalid
    path = tmp_path / "results.json"
    path.write_text(json.dumps(data), "utf8")
    with pytest.raises(ValueError, match=f"invalid query verdict {field}"):
        RunResult.read(path)
    for fmt in ("md", "junit"):
        assert main(["report", str(path), "--format", fmt, "--details"]) == 2
        captured = capsys.readouterr()
        assert "PRIVATE" not in captured.out + captured.err


def test_version_only_affects_query_cases(make_case):
    # R11 scenario: Comparable query evidence
    for case in [make_case([{"numeric": 12}]), make_case([{"query_contains": "SELECT"}])]:
        fields = [
            case.question,
            case.expected_answer,
            case.repeat,
            case.policy,
            case.turns,
            [a.model_dump(mode="json", exclude_none=True) for a in case.expect],
        ]
        if case.expect[0].kind == "query_contains":
            assert case_hash(case) != fingerprint(fields)
            fields.append("generated-query-v1")
        assert case_hash(case) == fingerprint(fields)
