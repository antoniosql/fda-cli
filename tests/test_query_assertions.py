"""Author and evaluate literal query checks without a service connection."""

import json
from dataclasses import replace
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator
from pydantic import ValidationError

from fda_cli.assertions import EvalContext, combine, evaluate
from fda_cli.cli import main
from fda_cli.suite.loader import load_suites
from fda_cli.suite.models import Suite
from fda_cli.targets import AgentResponse, Step

KINDS = ("query_contains", "query_not_contains")


@pytest.mark.parametrize("kind", KINDS)
def test_query_forms_and_schema(kind):
    # R11 scenario: Query assertion authoring
    schema = Path(__file__).resolve().parents[1] / "schema/suite.v1.json"
    validator = Draft202012Validator(json.loads(schema.read_text("utf8")))
    case = {"id": "total", "question": "Count?"}
    suite = {"version": 1, "agent": "sales", "cases": [case]}
    default = "all" if kind == "query_contains" else "any"
    for form in ("SUM", ["SUM", "FROM"], {"values": ["SUM", "FROM"]}):
        case["expect"] = [{kind: form}]
        validator.validate(suite)
        params = Suite.model_validate(suite).cases[0].expect[0].params
        assert params.mode == default and not params.case_sensitive and params.language is None
    for language in ("sql", "dax", "kql"):
        form = {"values": ["SUM"], "language": language, "mode": "any", "case_sensitive": True}
        case["expect"] = [{kind: form}]
        validator.validate(suite)
        assert Suite.model_validate(suite).cases[0].expect[0].params.model_dump() == form

    for invalid in (
        "",
        "  ",
        42,
        None,
        [],
        ["SUM", " "],
        ["SUM", 42],
        {},
        {"values": []},
        {"values": "SUM"},
        {"values": [""]},
        {"values": ["SUM"], "mode": "none"},
        {"values": ["SUM"], "case_sensitive": "true"},
        {"values": ["SUM"], "case_sensitive": 1},
        {"values": ["SUM"], "language": None},
        {"values": ["SUM"], "language": "python"},
        {"values": ["SUM"], "regex": True},
    ):
        case["expect"] = [{kind: invalid}]
        assert not validator.is_valid(suite)
        with pytest.raises(ValidationError):
            Suite.model_validate(suite)


@pytest.mark.parametrize(
    ("invalid", "line", "location"),
    [
        ("' \u0301 '", 7, "values.0"),
        ("\n          - PRIVATE\n          - '   '", 9, "1"),
        ("{PRIVATE: fragment}", 7, ""),
        ("\n          values: [PRIVATE]\n          mode: unknown", 9, "mode"),
        ("\n          values: [PRIVATE]\n          language: unknown", 9, "language"),
        ("\n          values: [PRIVATE]\n          case_sensitive: 1", 9, "case_sensitive"),
        ("\n          values: [PRIVATE, !!binary UFJJVkFURQ==]", 8, "values.1"),
    ],
)
def test_query_error_locations(invalid, line, location, write, monkeypatch, tmp_path, capsys):
    # R11 scenario: Query assertion authoring
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("fda_cli.auth.make_credential", lambda *_: pytest.fail("unexpected auth"))
    write(
        "fda-cli.yaml",
        "version: 1\nagents:\n  sales:\n    suites: suite.yaml\n"
        "    environments:\n      lab: {workspace_id: workspace, data_agent_id: demo}\n",
    )
    write(
        "suite.yaml",
        "version: 1\nagent: sales\ncases:\n  - id: count\n    question: PRIVATE\n"
        f"    expect:\n      - query_not_contains: {invalid}\n",
    )
    for cmd in (["validate"], ["run", "--agent", "sales", "--env", "lab"]):
        assert main(cmd) == 2
        output = capsys.readouterr()
        field = "query_not_contains" + (f".{location}" if location else "")
        assert f"suite.yaml:{line}: cases.0.expect.0.{field}" in output.err
        assert "PRIVATE" not in output.err + output.out


@pytest.mark.parametrize("language", ["sql", "kql", None])
def test_consistency_groups_require_compatible_query_languages(language, write):
    # R11 scenario: Query assertion authoring
    # R44 scenario: Reviewed groups and offline validation
    option = f", language: {language}" if language else ""
    suite = write(
        "suite.yaml",
        f"""version: 1
agent: sales
cases:
  - id: one
    question: Orders?
    consistency: {{group: orders, language: en}}
    expect: [{{query_contains: {{values: [PRIVATE], language: sql}}}}]
  - id: two
    question: ¿Pedidos?
    consistency: {{group: orders, language: es}}
    expect: [{{query_contains: {{values: [PRIVATE]{option}}}}}]
""",
    )
    result = load_suites([suite])
    assert result.ok == (language == "sql")
    if not result.ok:
        [problem] = result.problems
        assert "query_contains" in problem.message and "PRIVATE" not in problem.message


async def test_fragments_are_literal_and_local_to_one_step(make_case):
    # R11 scenario: Independent fragment checks
    steps = (
        Step("query", "SELECT  \n  [Région] FROM PRIVATE", "sql"),
        Step("query", "WHERE country = 'ES'", "sql"),
    )
    split = ["SELECT", "WHERE"]
    case = make_case(
        [
            {"query_contains": "  select [region]\tfrom  "},
            {"query_contains": split},
            {"query_contains": {"values": split, "mode": "any"}},
            {"query_not_contains": split},
            {"query_not_contains": {"values": split, "mode": "all"}},
            {"query_contains": "PRIVATE\nWHERE"},
            {"query_not_contains": "PRIVATE WHERE"},
            {"query_contains": "SELECT.*FROM"},
            {"query_contains": {"values": ["[region]"], "case_sensitive": True}},
            {"query_contains": {"values": ["[Region]"], "case_sensitive": True}},
        ]
    )
    verdicts = await evaluate(case, AgentResponse("PRIVATE WHERE", 1, steps), EvalContext())
    assert [v.status for v in verdicts] == [
        "pass",
        "fail",
        "pass",
        "fail",
        "pass",
        "fail",
        "pass",
        "fail",
        "fail",
        "pass",
    ]
    assert all(v.details["query_count"] == 2 for v in verdicts)
    assert all(set(v.details) == {"query_count", "reason_code"} for v in verdicts)
    assert all(fragment not in repr(verdicts) for fragment in ("PRIVATE", "SELECT", "WHERE"))
    assert combine(verdicts) == "fail"


async def test_only_selected_language_and_distinct_steps(make_case):
    # R11 scenario: Independent fragment checks
    sql = Step("query", "SELECT COUNT(*) FROM PRIVATE", "sql")
    kql = Step("query", "Orders | count", "kql")
    dax = Step("query", 'EVALUATE ROW("n", COUNTROWS(Orders))', "dax")
    steps = (sql, kql, dax, sql, Step("trace", "WHERE something"))
    case = make_case(
        [
            {"query_contains": {"values": ["| count"], "language": "kql"}},
            {"query_contains": {"values": ["EVALUATE"], "language": "dax"}},
            {"query_contains": {"values": ["EVALUATE"], "language": "sql"}},
            {"query_not_contains": {"values": ["PRIVATE"], "language": "dax"}},
            {"query_not_contains": {"values": ["PRIVATE"], "language": "sql"}},
            {"query_not_contains": ["DELETE", "PRIVATE"]},
        ]
    )
    verdicts = await evaluate(case, AgentResponse("EVALUATE", 1, steps), EvalContext())
    assert [v.status for v in verdicts] == ["pass", "pass", "fail", "pass", "fail", "fail"]
    assert [v.details["query_count"] for v in verdicts] == [1, 1, 1, 1, 1, 3]
    assert "PRIVATE" not in repr(verdicts)


@pytest.mark.parametrize(
    ("steps", "language"),
    [
        (None, None),
        ((), None),
        (42, None),
        ((Step("query", " \t "),), None),
        ((Step("trace", "SELECT"),), None),
        ((Step("query", "SELECT"), Step("query", "")), None),
        ((Step("query", "SELECT"), Step("query", 42)), None),
        ((Step("query", "SELECT"), Step("query", "\u0301")), None),
        ((Step("query", "SELECT", "other"),), None),
        ((Step("query", "SELECT"), {"query": "DELETE"}), None),
        ((Step("query", "SELECT"), Step(None, "DELETE")), None),
        ((Step("query", "SELECT", "dax"),), "sql"),
        ((Step("query", "SELECT"),), "sql"),
        ((Step("query", "SELECT", "sql"), Step("query", "DELETE")), "sql"),
        ((Step("query", "SELECT", "sql"), Step("query", " ", "dax")), "sql"),
    ],
)
async def test_incomplete_evidence_never_passes(steps, language, make_case):
    # R11 scenario: Missing or incomplete evidence
    option = {"language": language} if language else {}
    checks = [
        {"query_contains": {"values": ["SELECT"], **option}},
        {"query_not_contains": {"values": ["DELETE"], **option}},
    ]
    case = replace(make_case(checks), reference_query="SELECT 1")
    response = AgentResponse("SELECT 1", 1, steps, raw={"query": "SELECT 1"})
    verdicts = await evaluate(case, response, EvalContext())
    assert all(v.status == "skipped" and v.reason for v in verdicts)
    assert all(
        v.details == {"query_count": 0, "reason_code": "query_unavailable"} for v in verdicts
    )
    assert combine(verdicts) == "skipped"
    for answer, expected in (("SELECT", "pass"), ("DELETE", "fail")):
        mixed = make_case([*checks, {"contains": answer}])
        assert combine(await evaluate(mixed, response, EvalContext())) == expected


async def test_unlabelled_steps_remain_usable_without_language(make_case):
    # R11 scenario: Independent fragment checks
    case = make_case([{"query_contains": "SELECT"}, {"query_not_contains": ["DELETE", "DROP"]}])
    response = AgentResponse("DELETE", 1, (Step("query", "SELECT 1"),))
    assert combine(await evaluate(case, response, EvalContext())) == "pass"
