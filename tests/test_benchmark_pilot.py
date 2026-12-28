"""Audit checks, quality and time using one shared control (R41)."""

import json
from dataclasses import replace

import pytest

from fda_cli.benchmark_pilot import measure
from fda_cli.config import ConfigError
from fda_cli.suite.benchmark import Material
from fda_cli.suite.benchmark_pilot import LoadedPilot, LoadedSession, Minutes, PilotPlan
from fda_cli.suite.models import AssertionSpec, Suite, resolve


def _session(group, method, owner):
    minutes = Minutes(
        preparation=1,
        drafting=owner - 3,
        verification=1,
        corrections=1,
        model_wait=43 if method == "assisted" else 0,
        engineering=20,
    )
    return LoadedSession(method, group, minutes, [])


@pytest.fixture
def pilot():
    sessions = [
        _session("a", "manual", 12),
        _session("b", "assisted", 6),
        _session("b", "manual", 18),
        _session("a", "assisted", 15),
    ]
    reviewers = [
        {
            "id": f"PRIVATE-{i}",
            **{s.method: {"group": s.group, "minutes": s.minutes} for s in sessions[i : i + 2]},
        }
        for i in (0, 2)
    ]
    plan = PilotPlan.model_validate(
        {
            "version": 1,
            "sample": "observed",
            "material": "PRIVATE.yaml",
            "pairs": [{"a": "orders", "b": "sales-alt"}],
            "reviewers": reviewers,
        }
    )
    requests, evidence = [], []
    for group, key, period, amount in (
        ("a", "orders", "2024", 48301),
        ("b", "sales-alt", "2025", 53901),
    ):
        scope = {"metric": "PRIVATE", "period": period, "filters": ["web", "Spain"]}
        requests.append({"id": key, "scope": scope, "revision": "original"})
        for revision, value in [("original", amount), ("original", amount), ("latest", amount + 1)]:
            evidence.append(
                {"source": "PRIVATE", "scope": scope, "revision": revision, "value": value}
            )
        numeric = {
            "value": amount,
            "scope": {**scope, "locale": "es-ES", "filters": ["Spain", "web"]},
        }
        suite = Suite.model_validate(
            {
                "version": 1,
                "agent": "PRIVATE",
                "cases": [
                    {
                        "id": key + suffix,
                        "question": "PRIVATE " + wording,
                        "expect": [{"numeric": numeric}],
                    }
                    for suffix, wording in [("", "Count?"), ("-alt", "How many?")]
                ],
            }
        )
        for session in sessions:
            if session.group == group:
                session.cases.extend(resolve(suite, "PRIVATE.yaml"))
    material = Material.model_validate(
        {
            "version": 1,
            "agent": "PRIVATE",
            "requests": requests,
            "evidence": evidence,
        }
    )
    return LoadedPilot(plan, material, sessions)


def _change(session, assertion):
    session.cases[0] = replace(session.cases[0], expect=(AssertionSpec.model_validate(assertion),))


def test_effort_counts_reviewer_questions_once_and_weights_by_cases(pilot):
    # R41 scenario: Paired effort and quality
    # One reviewer submitted only the alternate question. This is still one question.
    pilot.sessions[0].cases.pop(0)
    result = measure(pilot)
    assert result["sample"] == "observed" and result["reviewers"] == 2
    assert "PRIVATE" not in json.dumps(result) and "48301" not in json.dumps(result)
    manual = result["manual"]
    assert manual["owner_minutes"] == 30
    assert manual["minutes"]["drafting"] == 24 and manual["minutes"]["engineering"] == 40
    assert manual["accepted_cases"] == manual["correct"] == 3
    assert manual["covered_questions"] == manual["verified_questions"] == 2
    assert manual["accuracy"] == manual["verified_coverage"] == manual["coverage"] == 1
    assert manual["paraphrases"] == 1
    assert manual["minutes_per_accepted_case"] == manual["minutes_per_correct_case"] == 10
    assert manual["minutes_per_verified_question"] == 15
    assisted = result["assisted"]
    assert assisted["minutes"]["model_wait"] == 86
    assert assisted["owner_minutes"] == 21 and assisted["accepted_cases"] == 4
    assert result["comparison"] == {
        "warnings": [],
        "minutes_saved_per_correct_case": 4.75,
        "saving_pct": 47.5,
    }


@pytest.mark.parametrize("wrong_scope", [False, True])
def test_exact_check_even_with_tolerance_or_correct_value_in_another_scope(pilot, wrong_scope):
    # R41 scenario: Independent case audit
    first = pilot.sessions[0]
    original = first.cases[0].expect[0].numeric
    numeric = original.model_dump(exclude_none=True, exclude_unset=True)
    if wrong_scope:
        numeric["scope"]["period"] = "2025"
    else:
        numeric.update(value=original.value + 1, abs_tol=10000)
    _change(first, {"numeric": numeric})
    result = measure(pilot)
    assert result["manual"]["incorrect"] == 1 and result["manual"]["accuracy"] == 0.75
    assert result["assisted"]["incorrect"] == 0
    assert result["manual"]["verified_questions"] == 2  # A valid paraphrase remains.
    first.cases.pop()
    result = measure(pilot)
    assert result["manual"]["verified_coverage"] == 0.5
    assert result["manual"]["coverage"] == 1
    assert result["comparison"]["warnings"] == ["different_verified_questions"]
    assert result["comparison"]["saving_pct"] is None


@pytest.mark.parametrize("conflict", [True, False])
def test_unresolved_control_is_neither_correct_nor_incorrect(pilot, conflict):
    # R41 scenario: Independent case audit
    rows = pilot.material.evidence
    if conflict:
        rows.append(rows[0].model_copy(update={"value": 1}))
    else:
        del rows[:2]  # The independent row for the latest revision cannot replace these.
    result = measure(pilot)
    for method in ("manual", "assisted"):
        counts = result[method]
        assert counts["unresolved"] == counts["correct"] == 2
        assert counts["accuracy"] == 1 and counts["verified_coverage"] == 0.5
    assert result["comparison"]["warnings"] == ["unresolved_evidence"]
    assert result["comparison"]["minutes_saved_per_correct_case"] is None


@pytest.mark.parametrize("field", ["abs_tol", "rel_tol"])
def test_nonfinite_tolerance_rejected(pilot, field):
    # R41 scenario: Independent case audit
    _change(
        pilot.sessions[1], {"numeric": {"scope": {"metric": "X"}, "value": 20, field: float("inf")}}
    )
    with pytest.raises(ConfigError, match="fixed, scoped numeric"):
        measure(pilot)


@pytest.mark.parametrize(
    "check",
    [
        {"contains": "PRIVATE"},
        {"numeric": 100},
        {"numeric": {"scope": {"metric": "X"}, "value": float("inf")}},
        {
            "numeric": {
                "scope": {"metric": "X"},
                "reference": {"source": "trusted", "selection": "latest"},
            }
        },
    ],
)
def test_reject_unsupported_cases(pilot, check):
    # R41 scenario: Independent case audit
    _change(pilot.sessions[1], check)
    with pytest.raises(ConfigError, match="fixed, scoped numeric"):
        measure(pilot)


def test_duplicate_wording_is_not_a_paraphrase(pilot):
    # R41 scenario: Independent case audit
    session = pilot.sessions[0]
    session.cases[1] = replace(session.cases[1], question=" private    COUNT? ")
    with pytest.raises(ConfigError, match="distinct wording"):
        measure(pilot)


def test_no_accepted_cases_and_no_control(pilot):
    # R41 scenario: Paired effort and quality
    for session in pilot.sessions:
        if session.method == "manual":
            session.cases.clear()
    pilot.material.evidence.clear()
    result = measure(pilot)
    manual = result["manual"]
    assert manual["owner_minutes"] == 30 and manual["accepted_cases"] == 0
    assert manual["minutes_per_accepted_case"] is manual["minutes_per_correct_case"] is None
    assert manual["unsubmitted_questions"] == 2 and manual["coverage"] == 0
    assert manual["accuracy"] is result["assisted"]["accuracy"] is None
    assert "no_correct_cases" in result["comparison"]["warnings"]
    assert result["comparison"]["saving_pct"] is None


def test_unbalanced_and_different_verified_sets(pilot):
    # R41 scenario: Paired effort and quality
    plan = pilot.plan.model_copy(update={"reviewers": pilot.plan.reviewers[:1]})
    result = measure(LoadedPilot(plan, pilot.material, pilot.sessions[:2]))
    assert "unbalanced_assignments" in result["comparison"]["warnings"]
    assert result["comparison"]["minutes_saved_per_correct_case"] is None
    for s in pilot.sessions[:2]:
        s.cases.clear()
    result = measure(pilot)
    assert result["manual"]["verified_coverage"] == result["assisted"]["verified_coverage"] == 0.5
    assert result["comparison"]["warnings"] == ["different_verified_questions"]
    assert result["comparison"]["saving_pct"] is None
