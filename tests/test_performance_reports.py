"""Response timings in shared reports and offline replay (R46)."""

import xml.etree.ElementTree as ET
from pathlib import Path

from fda_cli.cli import main
from fda_cli.reporters import junit, markdown
from fda_cli.reporters.summary import metrics_summary
from fda_cli.results import Attempt, CaseResult, GateOutcome, RunMeta, RunResult
from fda_cli.targets import FakeTarget


def test_performance_gate_through_cli(write, tmp_path, monkeypatch, capsys):
    # R46 scenario: Optional p95 limits
    # R46 scenario: Comparable performance
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("fda_cli.auth.make_credential", lambda method: object())
    config = """version: 1
agents:
  sales:
    suites: cases.yaml
    environments:
      lab: {workspace_id: workspace, data_agent_id: demo}
run: {concurrency: 1}
gate: {max_p95_latency_s: 30, max_latency_regression_pct: 20}
"""
    write("fda-cli.yaml", config)
    write(
        "cases.yaml",
        """version: 1
agent: sales
cases:
  - id: orders
    question: Count orders.
    repeat: 2
    expect:
      - numeric: {value: 19, pick: first}
""",
    )
    times = iter([10, 12, 12.001, 15, 15, 31])
    monkeypatch.setattr(
        "fda_cli.targets.mcp_remote.McpRemoteTarget",
        lambda *args, **kwargs: FakeTarget({"Count orders.": "19"}, latency_s=next(times)),
    )
    args = ["run", "--agent", "sales", "--env", "lab"]
    assert main([*args, "--out", "original"]) == 0
    args.extend(["--baseline", "original/results.json", "--out", "now"])
    assert main(args) == 0
    assert "change +20.0% (1 case)" in capsys.readouterr().out
    assert main(args) == 1
    path = Path("now/results.json")
    result = RunResult.read(path)
    assert result.gate.latency["regression_pct"] == 20.01
    assert result.cases[0].latency_regression_pct == 20.01
    assert result.cases[0].status == "pass"
    for old, new in [("concurrency: 1", "concurrency: 2"), ("demo", "other")]:
        write("fda-cli.yaml", config.replace(old, new))
        assert main(args) == 0
        assert "no comparable timings" in capsys.readouterr().out
        assert RunResult.read(path).gate.latency["compared_cases"] == 0
    assert main(args) == 1
    assert RunResult.read(path).gate.reasons == ["p95 latency 31 s exceeds 30 s"]


def _case(name: str, *attempts: Attempt) -> CaseResult:
    return CaseResult(
        name,
        "sales",
        "test.yaml",
        "PRIVATE question",
        "major",
        [],
        "majority",
        "pass",
        attempts=list(attempts),
        repeat=len(attempts),
    )


def _run(*cases: CaseResult) -> RunResult:
    return RunResult(RunMeta("sales", "test", "remote", "start"), list(cases))


def _properties(suite: ET.Element) -> dict[str, str]:
    return {
        p.attrib["name"]: p.attrib["value"]
        for p in suite.findall("properties/property")
        if p.attrib["name"].startswith("latency.")
    }


def test_timing_gate_does_not_change_verdicts_on_replay(tmp_path: Path) -> None:
    # R46 scenario: Performance reports and replay
    case = _case("sales-region", Attempt("pass", 1, "PRIVATE answer"), Attempt("pass", 3))
    case.latency_regression_pct = 50
    result = _run(case)
    result.gate = GateOutcome(
        passed=False,
        reasons=["p95 latency increased 50% (max 20%)"],
        latency={"compared_cases": 1, "p95_s": 3.0, "baseline_p95_s": 2.0, "regression_pct": 50.0},
    )
    terminal = "\n".join(metrics_summary(result))
    report = markdown.render(result, result.gate)
    xml = junit.render(result)
    for output in (terminal, report, xml):
        assert "PRIVATE" not in output
    for output in (terminal, report):
        assert "Target latency · 2 measured · 0 missing" in output
        assert "Mean 2.000 s · median 2.000 s · std dev 1.000 s · CV 50.0%" in output
        assert "p90 3.000 s · p95 3.000 s · p99 3.000 s" in output
        assert "Comparable p95 3.000 s · baseline 2.000 s · change +50.0% (1 case)" in output
    assert "p95 3.000 s (+50.0%)" in report
    assert "Thresholds **FAILED**" in report
    suite = ET.fromstring(xml)
    assert suite.attrib["failures"] == "0"
    assert suite.find("testcase/failure") is None
    assert suite.findall("testcase")[0].attrib["time"] == "4.000"
    assert _properties(suite) == {
        "latency.count": "2",
        "latency.missing": "0",
        "latency.mean_s": "2.0",
        "latency.median_s": "2.0",
        "latency.p90_s": "3.0",
        "latency.p95_s": "3.0",
        "latency.p99_s": "3.0",
        "latency.stddev_s": "1.0",
        "latency.cv": "0.5",
        "latency.compared_cases": "1",
        "latency.comparable_p95_s": "3.0",
        "latency.baseline_p95_s": "2.0",
        "latency.regression_pct": "50.0",
    }

    saved = tmp_path / "results.json"
    result.write(saved)
    for fmt, expected in (("md", report), ("junit", xml)):
        output = tmp_path / f"report.{fmt}"
        assert main(["report", str(saved), "--format", fmt, "--out", str(output)]) == 0
        assert output.read_text("utf-8") == expected


def test_only_measured_cases_appear_in_slowest_table() -> None:
    # R46 scenario: Slowest questions
    result = _run(
        _case("missing", Attempt("pass")),
        _case("slow", Attempt("pass", 7), Attempt("pass", 9)),
        *(_case(name, Attempt("pass", 4)) for name in ("e", "d", "c", "b", "a")),
    )
    rows = [line for line in metrics_summary(result) if " measured · mean " in line]
    assert [row.split()[0] for row in rows] == ["slow", "a", "b", "c", "d"]
    assert "2 measured · mean 8.000 s · p95 9.000 s" in rows[0]
    report = markdown.render(result, None)
    table = report.split("## Response times")[1].split("## Cases")[0]
    assert "| `slow` | 2 | 8.000 s | 9.000 s |" in table
    assert "`e`" not in table and "`missing`" not in table
    assert "PRIVATE" not in report


def test_invalid_readings_do_not_reach_junit_times() -> None:
    # R46 scenario: Distribution and coverage
    case = _case(
        "missing",
        Attempt("pass"),
        Attempt("pass", -2),
        Attempt("pass", True),
        Attempt("pass", float("nan")),
        Attempt("pass", float("inf")),
        Attempt("error", 9, error="PRIVATE error"),
    )
    case.status = "error"
    result = _run(case)
    terminal = "\n".join(metrics_summary(result))
    report = markdown.render(result, None)
    for output in (terminal, report):
        assert "0 measured · 6 missing" in output
        assert "p95 n/a" in output and "CV n/a" in output
        assert "Slowest cases" not in output
        assert "PRIVATE" not in output
    xml = junit.render(result)
    assert "PRIVATE" not in xml
    suite = ET.fromstring(xml)
    assert suite.find("testcase/error") is not None
    assert suite.findall("testcase")[0].attrib["time"] == "0.000"
    assert _properties(suite) == {"latency.count": "0", "latency.missing": "6"}


def test_v1_results_recompute_timings_without_a_comparison(quickstart_dir: Path) -> None:
    # R46 scenario: Performance reports and replay
    result = RunResult.read(quickstart_dir / "sample-results.json")
    report = markdown.render(result, result.gate)
    assert "3 measured · 0 missing" in report
    assert "p95 2.000 s" in report
    assert "Comparable p95" not in report
    assert "Thresholds **PASSED**" in report
    props = _properties(ET.fromstring(junit.render(result)))
    assert props["latency.count"] == "3" and props["latency.p95_s"] == "2.0"
    assert "latency.baseline_p95_s" not in props


def test_unavailable_change_and_zero_baseline_remain_distinct() -> None:
    # R46 scenario: Optional p95 limits
    result = _run(_case("measured", Attempt("pass", 1)), _case("new", Attempt("pass", 3)))
    result.gate = GateOutcome(
        passed=True,
        latency={"compared_cases": 1, "p95_s": 1.0, "baseline_p95_s": 0.0, "regression_pct": None},
    )
    for output in ("\n".join(metrics_summary(result)), markdown.render(result, result.gate)):
        assert "p95 3.000 s" in output
        assert "Comparable p95 1.000 s · baseline 0.000 s · change n/a" in output
    props = _properties(ET.fromstring(junit.render(result)))
    assert props["latency.p95_s"] == "3.0"
    assert props["latency.comparable_p95_s"] == "1.0"
    assert props["latency.baseline_p95_s"] == "0.0"
    assert "latency.regression_pct" not in props


def test_junit_omits_overflowing_testcase_total() -> None:
    # R46 scenario: Performance reports and replay
    result = _run(_case("overflow", Attempt("pass", 1e308), Attempt("pass", 1e308)))
    suite = ET.fromstring(junit.render(result))
    assert "time" not in suite.findall("testcase")[0].attrib
    assert _properties(suite)["latency.count"] == "2"
