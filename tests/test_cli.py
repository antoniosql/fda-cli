import json
import shutil

from fda_cli import exit_codes
from fda_cli.cli import main
from fda_cli.results import RunResult
from fda_cli.suite.loader import load_suites
from fda_cli.targets import FakeTarget


def test_validate_example_project(quickstart_dir) -> None:  # R1 scenario
    assert main(["validate", "--config", str(quickstart_dir / "fda-cli.yaml")]) == exit_codes.OK


def test_quickstart_kpi_runs_without_a_judge(quickstart_dir, tmp_path, monkeypatch) -> None:
    # R4 and R9 scenarios: the local quickstart selects a deterministic check without a judge.
    config = tmp_path / "fda-cli.yaml"
    shutil.copyfile(quickstart_dir / "fda-cli.yaml", config)
    shutil.copytree(quickstart_dir / "tests", tmp_path / "tests")
    monkeypatch.setenv("FDA_CLI_WORKSPACE_ID", "local-workspace")
    monkeypatch.setenv("FDA_CLI_SALES_AGENT_ID", "local-agent")
    monkeypatch.delenv("FDA_CLI_JUDGE_ENDPOINT", raising=False)
    monkeypatch.delenv("FDA_CLI_JUDGE_MODEL", raising=False)
    target = FakeTarget({"What was the total revenue in 2025?": "€1,234,567.89"})

    def make_target(url, credential, **kwargs):
        assert url.endswith("/workspaces/local-workspace/dataagents/local-agent/agent")
        return target

    monkeypatch.setattr("fda_cli.auth.make_credential", lambda method: None)
    monkeypatch.setattr("fda_cli.targets.mcp_remote.McpRemoteTarget", make_target)
    monkeypatch.chdir(tmp_path)
    assert main(["run", "--agent", "sales", "--env", "local", "--tags", "kpi"]) == exit_codes.OK
    result = RunResult.read(tmp_path / "out" / "results.json")
    assert result.usage.questions_asked == 3 and result.usage.judge_calls == 0
    assert result.count("pass") == 1


def test_offline_example_shows_which_attempt_failed(quickstart_dir, capsys) -> None:
    # R5 and R15 scenarios: the majority passes, but the second attempt fails.
    command = ["report", str(quickstart_dir / "sample-results.json")]
    assert main(command) == exit_codes.OK
    report = capsys.readouterr().out
    assert "1 pass" in report and "1 unstable" in report
    assert "pass, fail, pass" in report
    assert "980,000" not in report and "980000" not in report
    assert main([*command, "--details"]) == exit_codes.OK
    assert "Attempt 2 (fail): 'The total was €980,000.'" in capsys.readouterr().out


def test_validate_bad_suite_exits_2(write) -> None:
    f = write("bad.yaml", "version: 1\nagent: x\ncases: []\n")
    assert main(["validate", str(f), "--config", "missing.yaml"]) == exit_codes.CONFIG_ERROR


def test_local_run_uses_saved_baseline(write, tmp_path, monkeypatch, capsys) -> None:
    config = write(
        "project/fda-cli.yaml",
        """\
version: 1
agents:
  sales:
    suites: suites
    environments:
      local: {workspace_id: demo, data_agent_id: demo}
gate: {max_drop_pp: null, max_new_failures: 0}
""",
    )
    write(
        "project/suites/sales.yaml",
        """\
version: 1
agent: sales
cases:
  - id: units-sold
    question: How many units sold?
    severity: major
    expect:
      - numeric: 10
""",
    )
    for key in ("GITHUB_SHA", "GITHUB_REF", "BUILD_SOURCEVERSION", "BUILD_SOURCEBRANCH"):
        monkeypatch.delenv(key, raising=False)
    target = FakeTarget({"How many units sold?": ["10", "9", "9"]})
    monkeypatch.setattr("fda_cli.auth.make_credential", lambda method: None)
    monkeypatch.setattr("fda_cli.targets.mcp_remote.McpRemoteTarget", lambda *a, **kw: target)

    run = ["run", "--config", str(config), "--agent", "sales", "--env", "local"]
    baseline = config.parent / ".fda-cli/baselines/sales.json"
    previous = tmp_path / "previous"
    current = tmp_path / "current"
    assert main([*run, "--out", str(previous)]) == exit_codes.OK
    assert not baseline.exists()
    # R15 scenario: read a local evaluation in the terminal.
    output = capsys.readouterr().out
    assert "1 pass" in output and "0 unstable" in output
    assert "thresholds PASSED" in output and str(previous / "report.md") in output

    # R14 scenario: explicitly save a reviewed run, independently of any Git branch.
    results = previous / "results.json"
    update = ["baseline", "update", "--config", str(config), "--from", str(results)]
    assert main(update) == exit_codes.OK
    assert baseline.read_bytes() == results.read_bytes()

    # R13 scenario: a noncritical regression exceeds the configured limit.
    assert main([*run, "--out", str(current)]) == exit_codes.GATE_FAILED
    # R12 scenario: a previously passing case now fails against the selected baseline.
    saved = current / "results.json"
    [case] = RunResult.read(saved).cases
    assert case.baseline_status == "regression"
    assert baseline.read_bytes() == results.read_bytes()

    # R12 scenario: an explicit reference takes precedence over the saved default.
    snapshot = saved.read_bytes()
    assert main([*run, "--baseline", str(saved), "--out", str(tmp_path / "next")]) == 0
    assert saved.read_bytes() == snapshot
    assert baseline.read_bytes() == results.read_bytes()

    # R15 scenario: reproduce a report offline after the baseline and config have moved.
    baseline.rename(tmp_path / "archived.json")
    config.rename(tmp_path / "archived.yaml")
    rendered = tmp_path / "report.md"
    assert main(["report", str(saved), "--out", str(rendered)]) == exit_codes.OK
    assert rendered.read_bytes() == (current / "report.md").read_bytes()
    assert "Thresholds **FAILED**" in rendered.read_text("utf-8")
    assert "regressions" in rendered.read_text("utf-8")
    assert len(target.calls) == 3


def test_report_older_results_without_a_decision(tmp_path, capsys) -> None:
    # R15 scenario: older results can be inspected without inventing a verdict.
    path = tmp_path / "old.json"
    meta = {"agent": "sales", "environment": "local", "mode": "remote", "started_at": "t"}
    path.write_text(json.dumps({"meta": meta, "cases": []}), "utf-8")
    assert main(["report", str(path)]) == exit_codes.OK
    report = capsys.readouterr().out
    assert "decision unavailable" in report
    assert "PASSED" not in report and "FAILED" not in report


def test_import_csv(write, tmp_path) -> None:  # R3 scenario
    csv = write(
        "gt.csv",
        "question,expected_answer\n"
        'Total sales outside of the US,"19,968,887.95"\n'
        "Total sales outside of the US,dup\n",
    )
    out = tmp_path / "imported.yaml"
    assert main(["import", str(csv), "--agent", "sales", "--out", str(out)]) == exit_codes.OK
    result = load_suites([out])
    assert result.ok, result.problems
    assert [c.id for c in result.cases] == [
        "total-sales-outside-of-the-us",
        "total-sales-outside-of-the-us-2",
    ]
    assert result.cases[0].expect[0].kind == "llm_judge"


def test_not_implemented_commands_exit_2() -> None:
    assert main(["suggest", "out/results.json"]) == exit_codes.CONFIG_ERROR
