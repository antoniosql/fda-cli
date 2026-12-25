from fda_cli.suite.loader import load_suites

VALID = """\
version: 1
agent: sales
defaults:
  severity: major
  tags: [sales]
cases:
  - id: total-2025
    question: "What was the total revenue in 2025?"
    severity: critical
    tags: [kpi]
    expect:
      - numeric: { value: 1234567.89, rel_tol: 0.001 }
  - id: top-channel
    question: "Which channel generated the most revenue?"
    expect:
      - contains: ["Online"]
"""


def test_valid_suite_applies_defaults(write) -> None:
    f = write("core.yaml", VALID)
    result = load_suites([f])
    assert result.ok, result.problems
    first, second = result.cases
    assert first.severity == "critical"
    assert second.severity == "major"
    assert first.tags == ("sales", "kpi")
    assert first.repeat == 1 and first.policy == "majority"


def test_unknown_key_reports_file_line_and_key(write) -> None:  # R1 scenario
    f = write("bad.yaml", VALID.replace("    severity: critical\n", "    severty: critical\n"))
    result = load_suites([f])
    assert not result.ok
    problem = result.problems[0]
    assert problem.file == str(f)
    assert problem.line == 9
    assert "unknown key 'severty'" in problem.message


def test_assertion_with_two_keys_is_rejected(write) -> None:
    bad = VALID.replace(
        '      - contains: ["Online"]\n', '      - contains: ["Online"]\n        regex: "x"\n'
    )
    result = load_suites([write("two.yaml", bad)])
    assert not result.ok
    assert "exactly one key" in result.problems[0].message


def test_duplicate_ids_across_files(write) -> None:
    a = write("suites/a.yaml", VALID)
    write("suites/b.yaml", VALID)
    result = load_suites([a.parent])
    assert any("duplicate case id" in p.message for p in result.problems)


def test_filters_by_tags_and_severity(write) -> None:  # R2 scenario
    f = write("core.yaml", VALID)
    result = load_suites([f], tags=["kpi"], severities=["critical"])
    assert [c.id for c in result.cases] == ["total-2025"]


def test_example_suite_is_valid(quickstart_dir) -> None:
    result = load_suites([quickstart_dir / "tests"])
    assert result.ok, result.problems
    assert len(result.cases) >= 4
