import asyncio
import json
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator
from pydantic import ValidationError
from ruamel.yaml import YAML

from fda_cli.assertions import EvalContext
from fda_cli.baseline import evaluate_gate
from fda_cli.cli import main
from fda_cli.config import GateConfig
from fda_cli.metrics import case_hash
from fda_cli.references import load_history
from fda_cli.results import RunMeta, RunResult
from fda_cli.runner import Runner
from fda_cli.suite.loader import load_suites
from fda_cli.suite.models import NumericReference, NumericSpec, Suite
from fda_cli.targets import FakeTarget

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "revisions"
SEPTEMBER = datetime(2025, 9, 1, tzinfo=UTC)
LATEST = NumericReference(source="finance", selection="latest")
ORIGINAL = "Revenue Q2 2025 was EUR 10,000,000."
RESTATED = "Revenue Q2 2025 was EUR 10,400,000."


@pytest.mark.parametrize(("answer", "expected"), [(ORIGINAL, "fail"), (RESTATED, "pass")])
async def test_restatement(cases, answer, expected):
    # R40 scenario: Correct answer after a restatement
    # R40 scenario: Stale answer matches the old expectation
    base = await run(cases[:1], load_history(EXAMPLE / "july.yaml"), ORIGINAL)
    current = await run(cases[:1], load_history(EXAMPLE / "september.yaml"), answer)
    gate = evaluate_gate(current, base, GateConfig())
    [latest] = current.cases
    assert latest.status == expected
    assert latest.baseline_status == "excluded"
    assert set(latest.diagnostics) == {"data_change", "outdated_expectation"}
    assert gate.passed == (expected == "pass")
    assert gate.pass_rate is gate.baseline_pass_rate is None
    assert gate.compared_cases == 0 and not gate.regressions and not latest.deltas_pp
    assert "no comparable cases" in gate.warnings[-1]
    if expected == "fail":
        assert gate.reasons == [f"critical cases failing: {latest.id}"]


async def test_frozen_regression(cases):
    # R40 scenario: Regression on frozen data
    history = load_history(EXAMPLE / "july.yaml")
    base = await run(cases[:1], history, ORIGINAL)
    current = await run(cases[:1], history, "Revenue Q2 2025 was EUR 9,500,000.")
    gate = evaluate_gate(current, base, GateConfig(fail_on_critical=False))
    [latest] = current.cases
    assert latest.diagnostics == ["agent_regression"]
    assert latest.baseline_status == "regression"
    assert not gate.passed and gate.regressions == [latest.id]
    assert gate.compared_cases == 1 and gate.pass_rate == 0 and gate.baseline_pass_rate == 1
    assert latest.deltas_pp["attempt_pass_rate"] == -100


async def test_mixed_pairs(cases, make_case):
    # R40 scenario: Partially comparable suite
    plain = make_case([{"numeric": 10}])
    latest, original, july = cases
    before = await run(
        [latest, original, plain], load_history(EXAMPLE / "july.yaml"), ORIGINAL, RESTATED, "10"
    )
    after = await run(
        [latest, original, july, plain],
        load_history(EXAMPLE / "september.yaml"),
        RESTATED,
        ORIGINAL,
        ORIGINAL,
        "8",
    )
    gate = evaluate_gate(after, before, GateConfig())
    assert not gate.passed and gate.compared_cases == 1
    assert gate.regressions == [plain.id]
    assert after.pass_rate == 0.75 and before.pass_rate == 2 / 3
    assert gate.pass_rate == 0 and gate.baseline_pass_rate == 1
    assert any("100.0 pp" in reason for reason in gate.reasons)
    assert all(c.comparison_exclusion and not c.deltas_pp for c in after.cases[:3])
    assert all(any(c.id in w for w in gate.warnings) for c in after.cases[:3])
    assert after.cases[1].baseline_status == "excluded" and not after.cases[1].diagnostics
    assert after.cases[2].baseline_status == "new"


@pytest.mark.parametrize(
    "change",
    [
        "snapshot",
        "identity",
        "visibility",
        "revision",
        "amount",
        "question",
        "hash",
        "judge",
        "unstable",
        "missing",
        "unknown",
    ],
)
async def test_do_not_attribute_changes(cases, change):
    history = load_history(EXAMPLE / "july.yaml")
    before = await run(cases[:1], history, ORIGINAL)
    after = await run(cases[:1], history, RESTATED)
    [previous] = before.cases
    if change == "judge":
        before.meta.judge_hash = "different"
    elif change == "hash":
        previous.evaluation_hash = "different"
    elif change == "question":
        previous.question = "Different?"
    elif change == "unstable":
        previous.unstable = True
    elif change == "missing":
        previous.references.clear()
    else:
        update = (
            {"amount": "99000"}
            if change == "amount"
            else ({"identity": None} if change == "unknown" else {change: "different"})
        )
        previous.references["0"] = replace(previous.references["0"], **update)
    gate = evaluate_gate(after, before, GateConfig(fail_on_critical=False))
    assert gate.passed and gate.warnings and gate.compared_cases == 0
    assert not gate.regressions and not after.cases[0].diagnostics
    assert after.cases[0].status == "fail" and not after.cases[0].deltas_pp


@pytest.fixture
def cases():
    return load_suites([EXAMPLE / "suite.yaml"]).cases


async def run(cases, history, *answers, start=SEPTEMBER):
    target = FakeTarget({c.question: a for c, a in zip(cases, answers, strict=True)})
    results = await Runner(target, EvalContext()).run(cases, history=history, started_at=start)
    return RunResult(RunMeta("sales", "local", "remote", start.isoformat()), results)


async def test_repeat_crosses_approval(cases):
    # R40 scenario: Approval during repeated attempts
    history = load_history(EXAMPLE / "september.yaml")
    case = replace(cases[0], repeat=2, reference_query="INERT PRIVATE TEXT")
    restatement = history.records.pop(1)

    def publish(_):
        if restatement not in history.records:
            history.records.append(restatement)
        return ORIGINAL

    first = await run([case], history, publish)
    second = await run([case], history, ORIGINAL)
    assert [a.status for a in first.cases[0].attempts] == ["pass", "pass"]
    assert first.cases[0].references["0"].revision == "A"
    assert [a.status for a in second.cases[0].attempts] == ["fail", "fail"]
    assert second.cases[0].references["0"].revision == "B"
    assert second.cases[0].diagnostics == ["outdated_expectation"]


async def test_two_runs_can_share_evaluators_without_sharing_history(cases):
    ctx = EvalContext()

    async def evaluate(name, answer):
        target = FakeTarget({cases[0].question: answer})
        history = load_history(EXAMPLE / f"{name}.yaml")
        [case] = await Runner(target, ctx).run(cases[:1], history=history, started_at=SEPTEMBER)
        return case.status, case.references["0"].revision

    assert await asyncio.gather(evaluate("july", ORIGINAL), evaluate("september", RESTATED)) == [
        ("pass", "A"),
        ("pass", "B"),
    ]
    assert not ctx.references


async def test_versioned_and_static_expectations(cases):
    # R40 scenario: Original and historical questions
    history = load_history(EXAMPLE / "september.yaml")
    result = await run(cases, history, RESTATED, ORIGINAL, ORIGINAL)
    assert result.pass_rate == 1
    assert [c.references["0"].revision for c in result.cases] == ["B", "A", "A"]
    assert [c.diagnostics for c in result.cases] == [["outdated_expectation"], [], []]
    latest = cases[0]
    check = latest.expect[0]
    spec = check.numeric.model_copy(update={"value": 10400000.005})
    within_tolerance = replace(latest, expect=(check.model_copy(update={"numeric": spec}),))
    result = await run([within_tolerance], history, ORIGINAL)
    assert result.pass_rate == 0 and not result.cases[0].diagnostics


async def test_no_fallback_to_suite(cases):
    # R40 scenario: Insufficient evidence
    history = load_history(EXAMPLE / "september.yaml")
    conflict = history.records[1].model_copy(update={"revision": "other"})
    for data, reason in [
        (None, "missing_approval"),
        (history.model_copy(update={"records": []}), "missing_approval"),
        (history.model_copy(update={"visibility": "Spain"}), "visibility_mismatch"),
        (
            history.model_copy(update={"records": [*history.records, conflict]}),
            "conflicting_approvals",
        ),
    ]:
        result = await run(cases[:1], data, ORIGINAL)
        [case] = result.cases
        assert case.status == "unclear" and case.diagnostics == [reason]
        assert case.attempts[0].verdicts[0].reason == reason
        assert case.references["0"].amount is None


def test_offline_suite_and_schema():
    # R40 scenario: Offline replay and legacy suites
    suite = EXAMPLE / "suite.yaml"
    assert main(["validate", str(suite), "--references", str(EXAMPLE / "july.yaml")]) == 0
    schema = Draft202012Validator(Suite.model_json_schema())
    schema.validate(YAML(typ="safe").load(suite))
    cases = load_suites([suite]).cases
    assert len({case_hash(c) for c in cases}) == 3
    assert cases[0].expect[0].numeric.value == 10000000
    assert cases[1].expect[0].numeric.value is None


@pytest.mark.parametrize(
    "spec",
    [
        {},
        {"reference": {"source": "finance", "selection": "latest"}},
        {"value": 10, "reference": None},
        {"value": None},
        {"scope": {"metric": "x"}, "reference": {"source": "finance", "selection": "as_of"}},
        {"scope": {"metric": "x"}, "reference": {"source": " ", "selection": "original"}},
        {"scope": {"metric": "x"}, "reference": {"source": "x", "selection": "future"}},
        {
            "scope": {"metric": "x"},
            "reference": {"source": "x", "selection": "latest", "as_of": "2025-08-20T09:00:00Z"},
        },
    ],
)
def test_invalid_reference_schema(spec):
    with pytest.raises(ValidationError):
        NumericSpec.model_validate(spec)
    assert not Draft202012Validator(NumericSpec.model_json_schema()).is_valid(spec)


@pytest.mark.parametrize("cutoff", ['"2025-07-12T10:00:00"', "1780000000", '"PRIVATE"'])
def test_zoned_timestamp_required(write, capsys, cutoff):
    path = write(
        "bad.yaml",
        (EXAMPLE / "suite.yaml").read_text("utf8").replace('"2025-07-31T23:59:59Z"', cutoff),
    )
    assert main(["validate", str(path)]) == 2
    error = capsys.readouterr().err
    assert "bad.yaml:" in error and "numeric.reference.as_of" in error and "PRIVATE" not in error


def test_invalid_history_is_private(write, capsys):
    file = write("history.yaml", "version: 1\nrecords: [PRIVATE]\n")
    assert main(["validate", str(EXAMPLE / "suite.yaml"), "--references", str(file)]) == 2
    error = capsys.readouterr().err
    assert "history.yaml" in error and "records.0" in error and "PRIVATE" not in error


def test_offline_reproduction(cases, write, tmp_path, monkeypatch, capsys):
    # R40 scenario: Offline replay and legacy suites
    monkeypatch.chdir(tmp_path)
    config = write(
        "fda-cli.yaml",
        "version: 1\nagents:\n  sales:\n    suites: suite.yaml\n"
        "    environments:\n      lab: {workspace_id: test, data_agent_id: demo}\n",
    )
    suite = write("suite.yaml", (EXAMPLE / "suite.yaml").read_text("utf8"))
    original_suite = suite.read_bytes()
    history = write("history.yaml", (EXAMPLE / "july.yaml").read_text("utf8"))
    target = FakeTarget(
        {
            cases[0].question: [ORIGINAL, RESTATED, ORIGINAL],
            cases[1].question: ORIGINAL,
            cases[2].question: ORIGINAL,
        }
    )
    monkeypatch.setattr("fda_cli.auth.make_credential", lambda method: None)
    monkeypatch.setattr("fda_cli.targets.mcp_remote.McpRemoteTarget", lambda *a, **k: target)
    command = ["run", "--agent", "sales", "--env", "lab", "--references", str(history)]
    assert main([*command, "--out", "july"]) == 0
    baseline = tmp_path / "july/results.json"
    saved = baseline.read_bytes()
    command.extend(["--baseline", str(baseline)])
    assert main([*command, "--out", "july"]) == 2
    assert "--out" in capsys.readouterr().err
    assert baseline.read_bytes() == saved and len(target.calls) == 3

    history.write_text((EXAMPLE / "september.yaml").read_text("utf8"), encoding="utf8")
    assert main(command) == 0
    assert main([*command, "--out", "stale"]) == 1
    assert suite.read_bytes() == original_suite and baseline.read_bytes() == saved
    stdout = capsys.readouterr().out
    assert "data_change" in stdout and "outdated_expectation" in stdout
    assert "Comparable cases 0/3" in stdout and "Frozen" in stdout
    assert len(target.calls) == 9

    # The history and config will no longer parse. Rendering only needs the stored result.
    history.write_text("invalid", encoding="utf8")
    config.write_text("invalid", encoding="utf8")
    for folder, passed in (("out", True), ("stale", False)):
        path = tmp_path / folder
        result_file = path / "results.json"
        result = RunResult.read(result_file)
        assert result.gate.passed is passed and result.gate.compared_cases == 0
        assert result.cases[0].references["0"].amount == "10400000.00"
        assert result.cases[0].references["0"].revision == "B"
        records = [
            json.loads(row) for row in (path / "results.jsonl").read_text("utf8").splitlines()
        ]
        assert {r["references"]["0"]["revision"] for r in records} == {"A", "B"}
        for kind, name in (("md", "report.md"), ("junit", "junit.xml")):
            copy = tmp_path / name
            assert main(["report", str(result_file), "--format", kind, "--out", str(copy)]) == 0
            assert copy.read_bytes() == (path / name).read_bytes()
            report = copy.read_text("utf8")
            assert "data_change" in report and "outdated_expectation" in report
            for value in (
                "10000000",
                "10400000",
                "10,000,000",
                "10,400,000",
                "finance",
                "all-markets",
                "S2",
                "Revenue Q2",
            ):
                assert value not in report and value not in stdout
    assert baseline.read_bytes() == saved and suite.read_bytes() == original_suite
    assert len(target.calls) == 9


@pytest.mark.parametrize(
    ("name", "selector", "expected"),
    [
        ("july", {"selection": "latest"}, "A"),
        ("september", {"selection": "original"}, "A"),
        ("september", {"selection": "latest"}, "B"),
        ("september", {"selection": "as_of", "as_of": "2025-07-31T23:59:59Z"}, "A"),
        ("september", {"selection": "as_of", "as_of": "2025-08-20T11:00:00+02:00"}, "B"),
    ],
)
def test_approval_cutoffs(name, selector, expected):
    # R40 scenario: Original and historical questions
    history = load_history(EXAMPLE / f"{name}.yaml")
    ref = NumericReference(source="finance", **selector)
    record, reason = history.select(ref, history.records[0].scope, SEPTEMBER)
    assert reason is None and record.revision == expected


def test_never_select_a_future_revision():
    history = load_history(EXAMPLE / "september.yaml")
    scope = history.records[0].scope
    july = datetime(2025, 7, 15, tzinfo=UTC)
    future = NumericReference(source="finance", selection="as_of", as_of=SEPTEMBER)
    assert history.select(future, scope, july)[0].revision == "A"
    frozen = history.model_copy(update={"frozen_at": july})
    assert frozen.select(LATEST, scope, SEPTEMBER)[0].revision == "A"
    assert history.select(LATEST, scope, datetime(2025, 7, 1, tzinfo=UTC)) == (
        None,
        "missing_approval",
    )


def test_only_independent_matching_approvals():
    # R40 scenario: Insufficient evidence
    history = load_history(EXAMPLE / "september.yaml")
    first, second, draft = history.records
    scope = first.scope
    for update in [
        {"metric": "profit"},
        {"period": "Q3 2025"},
        {"unit": "USD"},
        {"filters": ["Spain"]},
    ]:
        assert history.select(LATEST, scope.model_copy(update=update), SEPTEMBER) == (
            None,
            "missing_approval",
        )
    other = history.model_copy(update={"visibility": "Spain"})
    assert other.select(LATEST, scope, SEPTEMBER) == (None, "visibility_mismatch")
    for change in [
        {"revision": "different"},
        {"amount": first.amount},
        {"revision": first.revision, "approved_at": first.approved_at},
    ]:
        duplicate = second.model_copy(update=change)
        records = [first, draft, duplicate, second]
        if duplicate.revision == first.revision:
            records = [first, duplicate]
        conflict = history.model_copy(update={"records": records})
        assert conflict.select(LATEST, scope, SEPTEMBER) == (None, "conflicting_approvals")
    assert history.model_copy(update={"records": [draft]}).select(LATEST, scope, SEPTEMBER) == (
        None,
        "missing_approval",
    )
