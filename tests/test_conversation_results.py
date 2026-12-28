"""Conversation evidence, cost accounting and safe public reports (R7)."""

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
    TurnRecord,
    Usage,
    VerdictRecord,
)


def example():
    first = Attempt(
        "fail",
        latency_s=3,
        answer="FINAL response",
        task_recoveries=1,
        turns=[TurnRecord("PRIVATE first", 42, 2), TurnRecord("PRIVATE second", 72, 0)],
        verdicts=[VerdictRecord("llm_judge", "fail", "PRIVATE echoed prompt")],
    )
    second = Attempt(
        "error",
        error="PRIVATE server error",
        turns=[TurnRecord("PRIVATE changed", 81, 1)],
        failed_turn=2,
    )
    case = CaseResult(
        "follow-up",
        "sales",
        "suite.yaml",
        "PRIVATE final question",
        "major",
        [],
        "all",
        "incomplete",
        repeat=3,
        turns=["PRIVATE ¿Ventas?", "PRIVATE and Spain?"],
        attempts=[first, second],
    )
    skipped = replace(
        case, id="later", status="not_run", repeat=2, turns=["PRIVATE?"], attempts=[], metrics={}
    )
    simple = replace(
        case, id="one", status="pass", repeat=1, turns=[], attempts=[Attempt("pass", 2)], metrics={}
    )
    return RunResult(
        RunMeta("sales", "test", "remote", "start"),
        [case, skipped, simple],
        usage=Usage(questions_asked=6),
        gate=GateOutcome(False, reasons=["budget exhausted"]),
    )


def test_private_transcript_roundtrip(tmp_path):
    # R7 scenario: Private transcript and offline replay
    result = example()
    path = tmp_path / "results.json"
    result.write(path)
    row = tmp_path / "results.jsonl"
    stream = JsonlWriter(row)
    try:
        stream.write(result.cases[0])
    finally:
        stream.close()
    record = json.loads(row.read_text("utf8"))
    assert record == json.loads(path.read_text("utf8"))["cases"][0]
    assert record["turns"] == ["PRIVATE ¿Ventas?", "PRIVATE and Spain?"]
    first, second = record["attempts"]
    assert first["turns"] == [
        {"answer": "PRIVATE first", "latency_s": 42, "task_recoveries": 2},
        {"answer": "PRIVATE second", "latency_s": 72, "task_recoveries": 0},
    ]
    assert first["answer"] == "FINAL response" and first["failed_turn"] is None
    assert second["turns"][0]["answer"] == "PRIVATE changed"
    assert second["failed_turn"] == 2 and second["answer"] is None
    assert RunResult.read(path) == result


def test_questions_and_timing_use_distinct_denominators():
    # R7 scenario: Whole conversation budget
    # R7 scenario: Final response and failure
    result = example()
    metrics = result.metrics
    assert metrics["conversations"] == {
        "started": 2,
        "planned": 5,
        "questions_asked": 6,
        "questions_planned": 14,
    }
    case, skipped, single = result.cases
    assert case.metrics["conversations"]["questions_asked"] == 5
    assert skipped.metrics["conversations"]["questions_planned"] == 4
    assert skipped.metrics["conversations"]["questions_asked"] == 0
    assert "conversations" not in single.metrics
    assert metrics["started"] == 3 and metrics["planned"] == 6
    assert (
        metrics["tasks"]
        == case.metrics["tasks"]
        == {
            "completed": 4,
            "recovered": 3,
            "recoveries": 4,
        }
    )
    assert metrics["latency"]["count"] == 2 and metrics["latency"]["missing"] == 1
    assert metrics["latency"]["p95_s"] == 3


def test_shared_reports_and_replay(tmp_path):
    # R7 scenario: Private transcript and offline replay
    result = example()
    path = tmp_path / "results.json"
    data = result.to_dict()
    data["metrics"]["conversations"]["started"] = "PRIVATE unsafe count"
    data["cases"][0]["metrics"]["conversations"]["questions_asked"] = "PRIVATE unsafe count"
    path.write_text(json.dumps(data), "utf8")
    terminal = "\n".join(metrics_summary(result))
    md = markdown.render(result, result.gate)
    xml = junit.render(result)
    details = markdown.render(result, result.gate, details=True)
    for text in (terminal, md, xml, details):
        assert "PRIVATE" not in text
    for text in (terminal, md, xml):
        assert "FINAL response" not in text
    for text in (terminal, md, details):
        assert "Conversations 2/5 started · Questions 6/14 asked across all cases" in text
    assert "FINAL response" in details and "target error at turn 2 of 3" in details
    assert "Thresholds **FAILED**" in md
    suite = ET.fromstring(xml)
    props = {p.get("name"): p.get("value") for p in suite.findall("properties/property")}
    assert props["conversations.started"] == "2" and props["conversations.planned"] == "5"
    assert props["conversations.questions_asked"] == "6"
    assert props["conversations.questions_planned"] == "14"
    assert props["tasks.recoveries"] == "4"
    assert suite.findall("testcase")[0].get("time") == "3.000"
    for fmt, args, expected in (("md", [], md), ("md", ["--details"], details), ("junit", [], xml)):
        output = tmp_path / f"report.{fmt}"
        assert main(["report", str(path), "--format", fmt, "--out", str(output), *args]) == 0
        assert output.read_text("utf8") == expected


@pytest.mark.parametrize("bad", [True, -1, 0, 4, "PRIVATE invalid"])
def test_bad_failed_turn_is_not_rendered(bad, tmp_path, capsys):
    # R7 scenario: Private transcript and offline replay
    data = example().to_dict()
    data["cases"][0]["attempts"][1]["failed_turn"] = bad
    path = tmp_path / "bad.json"
    path.write_text(json.dumps(data), "utf8")
    assert main(["report", str(path), "--details"]) == 2
    output = capsys.readouterr()
    assert "PRIVATE" not in output.out + output.err


@pytest.mark.parametrize(
    "bad",
    [
        {"answer": "PRIVATE", "latency_s": -1},
        {"answer": 123, "latency_s": 1},
        {"answer": "PRIVATE", "latency_s": True},
        {"answer": "PRIVATE", "latency_s": 1, "task_recoveries": False},
        {"answer": "PRIVATE", "latency_s": 1, "task_id": "PRIVATE"},
    ],
)
def test_invalid_private_turn_is_rejected(bad):
    # R7 scenario: Private transcript and offline replay
    data = example().to_dict()
    data["cases"][0]["attempts"][0]["turns"][0] = bad
    with pytest.raises((TypeError, ValueError)):
        RunResult.from_dict(data)


@pytest.mark.parametrize("index", [0, 1])
def test_truncated_transcript_cannot_be_used_as_a_baseline(index):
    # R7 scenario: Private transcript and offline replay
    data = example().to_dict()
    data["cases"][0]["attempts"][index]["turns"].pop()
    with pytest.raises(ValueError, match="incomplete conversation"):
        RunResult.from_dict(data)


def test_legacy_replay_has_no_conversations(quickstart_dir):
    # R7 scenario: Private transcript and offline replay
    result = RunResult.read(quickstart_dir / "sample-results.json")
    assert "conversations" not in result.metrics
    assert "Conversations" not in markdown.render(result, result.gate)
    assert "conversations." not in junit.render(result)


def test_ordered_history_and_context_version_affect_only_follow_ups(make_case):
    # R7 scenario: Comparable conversations
    simple = make_case([{"numeric": 19}])
    checks = [a.model_dump(mode="json", exclude_none=True) for a in simple.expect]
    fields = [simple.question, simple.expected_answer, simple.repeat, simple.policy]
    assert case_hash(simple) == fingerprint([*fields, (), checks])
    follow_up = replace(simple, turns=("one", "two"))
    assert case_hash(follow_up) == fingerprint(
        [*fields, follow_up.turns, checks, "client-conversation-v1"]
    )
    assert case_hash(follow_up) != case_hash(replace(follow_up, turns=("two", "one")))
