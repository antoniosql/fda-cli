"""R41 pilot assignments and times stay local and private."""

import pytest
from pydantic import ValidationError

from fda_cli.config import ConfigError
from fda_cli.suite.benchmark_pilot import Minutes, load_pilot

TIMES = "{preparation: 1, drafting: 0.5, verification: 2, corrections: 0}"
PLAN = f"""version: 1
sample: synthetic
material: private-control.yaml
pairs: [{{a: private-q1, b: private-q2-alt}}]
reviewers:
  - id: private-reviewer
    manual:
      group: a
      minutes: private-times.yaml
    assisted:
      group: b
      minutes: {TIMES}
      suite: private-cases.yaml
"""
CONTROL = """version: 1
agent: private-sales
requests:
  - id: private-q1
    scope: {metric: private-kpi, unit: EUR, period: Q1 2025, filters: [A]}
    revision: first
  - id: private-q2-alt
    scope: {metric: private-kpi, unit: EUR, period: Q2 2025, filters: [B]}
    revision: first
"""
CASE = """  - id: private-q2-alt-alt
    question: private wording?
    expect: [{numeric: 930482}]
"""
SUITE = "version: 1\nagent: private-sales\ncases:\n" + CASE


@pytest.fixture
def plan(write):
    write("pilot/private-control.yaml", CONTROL)
    write("pilot/private-times.yaml", TIMES[:-1] + ", model_wait: 5, engineering: 2}")
    write("pilot/private-cases.yaml", SUITE)
    return write("pilot/private-plan.yaml", PLAN)


def test_paired_sessions_with_paths_relative_to_plan(plan, monkeypatch, tmp_path):
    # R41 scenario: Matched reviewer assignments
    monkeypatch.chdir(tmp_path)
    loaded = load_pilot(plan)
    assert loaded.plan.sample == "synthetic" and not loaded.material.evidence
    manual, assisted = loaded.sessions
    assert (manual.method, manual.group, manual.cases) == ("manual", "a", [])
    assert (manual.minutes.model_wait, manual.minutes.engineering) == (5, 2)
    assert manual.minutes.owner_minutes == assisted.minutes.owner_minutes == 3.5
    assert (assisted.method, assisted.group) == ("assisted", "b")
    assert assisted.minutes.model_wait == assisted.minutes.engineering == 0
    assert [case.id for case in assisted.cases] == ["private-q2-alt-alt"]


@pytest.mark.parametrize("value", [-1, True, None, "1", float("inf"), float("nan")])
def test_minutes_require_finite_numbers(value):
    # R41 scenario: Matched reviewer assignments
    valid = dict(preparation=1, drafting=0, verification=0, corrections=0)
    for field in Minutes.model_fields:
        with pytest.raises(ValidationError):
            Minutes.model_validate({**valid, field: value})


def test_external_work_does_not_count_as_active(plan):
    # R41 scenario: Matched reviewer assignments
    plan.with_name("private-times.yaml").write_text(
        "{preparation: 0, drafting: 0, verification: 0, corrections: 0, engineering: 5}",
        encoding="utf-8",
    )
    with pytest.raises(ConfigError, match=r"reviewers.0.manual.minutes:1: .*positive finite"):
        load_pilot(plan)


@pytest.mark.parametrize(
    ("before", "after"),
    [
        ("version: 1", "version: true"),
        ("version: 1", "version: 1.0"),
        ("version: 1", "version: 2"),
        ("sample: synthetic", "sample: private"),
        ("sample: synthetic", ""),
        ("sample: synthetic", "private-unknown: true"),
        ("group: b", "group: a"),
        ("group: a", "group: c"),
        ("private-q2-alt", "private-q1"),
        ("private-q2-alt", "private-not-a-request"),
        ("private-times.yaml", "private-missing.yaml"),
        ("private-times.yaml", "."),
        ("private-control.yaml", "private-cases.yaml"),
        ("drafting: 0.5", "drafting: .inf"),
        ("corrections: 0", "corrections: true"),
        ("verification: 2", "verification: '0'"),
        ("verification: 2", "private-other: 2"),
        ("private-cases.yaml", "private-missing.yaml"),
        ("private-cases.yaml", "."),
    ],
)
def test_invalid_plan_does_not_echo_private_input(plan, before, after):
    # R41 scenario: Matched reviewer assignments
    plan.write_text(PLAN.replace(before, after), encoding="utf-8")
    with pytest.raises(ConfigError) as error:
        load_pilot(plan)
    assert "private" not in str(error.value)


@pytest.mark.parametrize(
    "change",
    [
        "metric: other, unit: EUR, period: Q2 2025, filters: [B]",
        "metric: private-kpi, unit: USD, period: Q2 2025, filters: [B]",
        "metric: private-kpi, unit: EUR, period: 2025-02, filters: [B]",
        "metric: private-kpi, unit: EUR, filters: [B]",
        "metric: private-kpi, unit: EUR, period: Q2 2025, filters: [A, B]",
        "metric: private-kpi, unit: EUR, period: Q1 2025, filters: [A], locale: en-US",
    ],
)
def test_unmatched_or_duplicate_requests(plan, change):
    # R41 scenario: Matched reviewer assignments
    field = "metric: private-kpi, unit: EUR, period: Q2 2025, filters: [B]"
    plan.with_name("private-control.yaml").write_text(CONTROL.replace(field, change), "utf-8")
    with pytest.raises(ConfigError, match=r"incompatible|distinct scopes"):
        load_pilot(plan)


@pytest.mark.parametrize(
    "control",
    [
        CONTROL.replace("revision: first", "revision: second", 1),
        CONTROL + "  - id: private-q3\n    scope: {metric: private-quantity}\n",
        CONTROL + "private-typo: NO\n",
    ],
)
def test_revision_and_unassigned_requests(plan, control):
    # R41 scenario: Matched reviewer assignments
    plan.with_name("private-control.yaml").write_text(control, "utf-8")
    with pytest.raises(ConfigError) as error:
        load_pilot(plan)
    assert "private" not in str(error.value)


@pytest.mark.parametrize(
    "suite",
    [
        SUITE.replace("private-sales", "wrong-agent"),
        SUITE.replace("private-q2-alt-alt", "private-q1-alt"),
        SUITE.replace("private-q2-alt-alt", "unknown"),
        SUITE.replace("numeric", "private-invalid"),
        SUITE + CASE,
    ],
)
def test_assigned_suite_must_be_valid(plan, suite):
    # R41 scenario: Matched reviewer assignments
    plan.with_name("private-cases.yaml").write_text(suite, "utf-8")
    with pytest.raises(ConfigError) as error:
        load_pilot(plan)
    assert "reviewers.0.assisted.suite" in str(error.value)
    assert "private" not in str(error.value) and "930482" not in str(error.value)


def test_reviewer_and_submission_uniqueness(plan):
    # R41 scenario: Matched reviewer assignments
    second = PLAN.split("reviewers:\n")[1].replace("manual:", "TEMP:")
    second = second.replace("assisted:", "manual:").replace("TEMP:", "assisted:")
    plan.write_text(PLAN + second, "utf-8")
    with pytest.raises(ConfigError, match="duplicate reviewer"):
        load_pilot(plan)
    second = second.replace("private-reviewer", "private-two")
    plan.write_text(PLAN + second.replace("private-cases.yaml", "./private-cases.yaml"), "utf-8")
    with pytest.raises(ConfigError, match=r"reviewers\.1\.manual\.suite: .*separate"):
        load_pilot(plan)
    second = second.replace("      suite: private-cases.yaml\n", "")
    plan.write_text(PLAN + second, "utf-8")
    with pytest.raises(ConfigError, match=r"reviewers\.1\.assisted\.minutes: .*separate"):
        load_pilot(plan)
    plan.write_text(
        (PLAN + second.replace("private-times.yaml", TIMES)).replace("synthetic", "observed"),
        "utf-8",
    )
    loaded = load_pilot(plan)
    assert loaded.plan.sample == "observed"
    assert [session.group for session in loaded.sessions] == ["a", "b", "b", "a"]
