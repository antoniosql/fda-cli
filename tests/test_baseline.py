from fda_cli.baseline import classify, evaluate_gate
from fda_cli.config import GateConfig
from fda_cli.reporters import junit, markdown
from fda_cli.results import Attempt, CaseResult, RunMeta, RunResult, VerdictRecord


def run(statuses: dict[str, str], *, critical: tuple[str, ...] = (), judge_hash="h1") -> RunResult:
    cases = [
        CaseResult(
            id=cid,
            agent="sales",
            suite_file="core.yaml",
            question=f"question {cid}",
            severity="critical" if cid in critical else "major",
            tags=[],
            policy="majority",
            status=status,  # type: ignore[arg-type]
            attempts=[Attempt(status=status, latency_s=1.0, answer="SECRET 42")],
        )
        for cid, status in statuses.items()
    ]
    meta = RunMeta(
        agent="sales", environment="local", mode="remote", started_at="t", judge_hash=judge_hash
    )
    return RunResult(meta=meta, cases=cases)


def test_classification() -> None:  # R12 scenario: regression
    base = run({"a": "pass", "b": "fail", "c": "pass"})
    cur = run({"a": "fail", "b": "pass", "c": "pass", "d": "fail"})
    classify(cur, base)
    assert {c.id: c.baseline_status for c in cur.cases} == {
        "a": "regression",
        "b": "fixed",
        "c": "still_passing",
        "d": "new",
    }


def test_drop_over_threshold_fails_gate() -> None:  # R13 scenario (92% -> 88%)
    base = run({f"c{i}": ("pass" if i < 23 else "fail") for i in range(25)})
    cur = run({f"c{i}": ("pass" if i < 22 else "fail") for i in range(25)})
    classify(cur, base)
    gate = evaluate_gate(cur, base, GateConfig(max_drop_pp=3, max_new_failures=None))
    assert not gate.passed
    assert "pass rate dropped 4.0 pp" in gate.reasons[0]


def test_failing_critical_blocks_even_without_baseline() -> None:  # R13 scenario: first run
    cur = run({"a": "fail"}, critical=("a",))
    classify(cur, None)
    gate = evaluate_gate(cur, None, GateConfig())
    assert not gate.passed
    assert gate.warnings == ["no baseline found: only absolute rules apply"]


def test_judge_change_skips_relative_rules() -> None:  # R13 scenario: judge changed
    base = run({"a": "pass"}, judge_hash="old")
    cur = run({"a": "fail"}, judge_hash="new")
    classify(cur, base)
    gate = evaluate_gate(cur, base, GateConfig())
    assert gate.passed
    assert "judge settings changed" in gate.warnings[0]


def test_reports_hide_answers_by_default() -> None:
    # R15 scenario: answers stay out of shared reports, including failure reasons.
    base = run({"a": "pass", "b": "pass"})
    cur = run({"a": "fail", "b": "error"})
    cur.cases[0].attempts[0].verdicts = [
        VerdictRecord("numeric", "fail", "expected 10, closest number found 912345.67"),
        VerdictRecord("llm_judge", "fail", "no, sensitive judge reply"),
    ]
    cur.cases[1].attempts[0].error = "agent returned an error: sensitive target reply"
    classify(cur, base)
    gate = evaluate_gate(cur, base, GateConfig())
    md = markdown.render(cur, gate)
    assert "<!-- fda-cli:" not in md
    assert "Regressions" in md
    for report in (md, junit.render(cur)):
        assert "numeric" in report and "llm_judge" in report
        assert "target error" in report
        assert "SECRET" not in report
        assert "912345.67" not in report and "sensitive" not in report
    detailed = markdown.render(cur, gate, details=True)
    assert "SECRET" in detailed and "912345.67" in detailed


def test_results_roundtrip(tmp_path) -> None:
    cur = run({"a": "pass"})
    cur.write(tmp_path / "results.json")
    again = RunResult.read(tmp_path / "results.json")
    assert again.cases[0].attempts[0].answer == "SECRET 42"
    assert again.meta.judge_hash == "h1"
