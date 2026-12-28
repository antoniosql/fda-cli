"""Author follow-ups and check complete conversation variants offline."""

import json
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

from fda_cli.cli import main
from fda_cli.suite.loader import load_suites


def test_order_and_original_wording(write, capsys, tmp_path, monkeypatch):
    # R7 scenario: Conversation authoring
    # R36 scenario: Offline compatibility warnings
    monkeypatch.chdir(tmp_path)
    suite = write(
        "sales.yaml",
        """version: 1
agent: sales
defaults: {repeat: 2}
cases:
  - id: yearly
    turns:
      - '  ¿Cuántas ventas?  '
      - |-
        En España,
        por favor.
    question: ' ¿Y en 2025? '
    expect: [{numeric: 12}]
  - id: empty
    turns: []
    question: Total?
    expect: [{numeric: 10}]
  - id: omitted
    question: Total?
    expect: [{numeric: 10}]
""",
    )
    result = load_suites([suite])
    assert result.ok, result.problems
    follow_up, empty, omitted = result.cases
    assert follow_up.questions == (
        "  ¿Cuántas ventas?  ",
        "En España,\npor favor.",
        " ¿Y en 2025? ",
    )
    assert empty.questions == omitted.questions == ("Total?",)
    assert main(["validate", str(suite)]) == 0
    [line] = capsys.readouterr().err.splitlines()
    assert "[yearly]" in line and "3 questions per attempt (repeat 2, 6 questions total)" in line
    assert not any(question.strip() in line for question in follow_up.questions)


@pytest.mark.parametrize(
    ("field", "line", "location"),
    [
        ("turns: PRIVATE", 5, "turns"),
        ("turns: null", 5, "turns"),
        ("turns: !!set {PRIVATE: null}", 5, "turns"),
        ("turns:\n      - PRIVATE\n      - '  '", 7, "turns.1"),
        ("turns: [null]", 5, "turns.0"),
        ("turns: [42]", 5, "turns.0"),
        ("turns: [false]", 5, "turns.0"),
        ("turns: [{question: PRIVATE}]", 5, "turns.0"),
        ("turns: [!!binary UFJJVkFURQ==]", 5, "turns.0"),
        ("turns: [PRIVATE]\n    question: '  '", 6, "question"),
        ("question: '    '", 5, "question"),
    ],
)
def test_invalid_questions_before_authentication(
    field, line, location, write, capsys, tmp_path, monkeypatch
):
    # R7 scenario: Conversation authoring
    # R44 scenario: Reviewed groups and offline validation
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("fda_cli.auth.make_credential", lambda *_: pytest.fail("unexpected auth"))
    write(
        "fda-cli.yaml",
        """version: 1
agents:
  sales:
    suites: sales.yaml
    environments:
      lab: {workspace_id: workspace, data_agent_id: demo}
""",
    )
    if location != "question":
        field += "\n    question: PRIVATE"
    write(
        "sales.yaml",
        f"""version: 1
agent: sales
cases:
  - id: orders
    {field}
    consistency: {{group: yearly, language: en}}
    expect: [{{numeric: 5}}]
""",
    )
    for args in (["validate"], ["run", "--agent", "sales", "--env", "lab"]):
        assert main(args) == 2
        out = capsys.readouterr()
        assert f"sales.yaml:{line}: cases.0.{location}:" in out.err
        assert "PRIVATE" not in out.err + out.out


def test_schema_matches_question_requirements():
    # R7 scenario: Conversation authoring
    path = Path(__file__).resolve().parents[1] / "schema/suite.v1.json"
    schema = Draft202012Validator(json.loads(path.read_text("utf-8")))
    case = {"id": "total", "expect": [{"numeric": 5}], "question": "Total?"}
    suite = {"version": 1, "agent": "sales", "cases": [case]}
    for value in ([], ["Year?", "Country?"]):
        case["turns"] = value
        schema.validate(suite)
    for value in (None, "Year?", [2], [" "], [""], [False]):
        case["turns"] = value
        assert not schema.is_valid(suite)
    case.update(turns=["Year?"], question=" \t")
    assert not schema.is_valid(suite)


@pytest.mark.parametrize(
    ("variant", "valid"),
    [
        ("[PRIVATE, 'Which year?']", False),
        ("['  private ', 'WHICH   YEAR?']", False),
        ("['Which year?', PRIVATE]", True),
        ("['PRIVATE Which year?']", True),
        ("[PRIVATE, 'Year requested?']", True),
        ("[]", True),
    ],
)
def test_variant_uniqueness_uses_ordered_questions(variant, valid, write):
    # R7 scenario: Conversation authoring
    # R44 scenario: Reviewed groups and offline validation
    suite = write(
        "sales.yaml",
        f"""version: 1
agent: sales
cases:
  - id: first
    turns: [PRIVATE, 'Which year?']
    question: Total?
    consistency: {{group: yearly, language: en}}
    expect: [{{numeric: 5}}]
  - id: second
    turns: {variant}
    question: ' TOTAL? '
    consistency: {{group: yearly, language: en}}
    expect: [{{numeric: 5}}]
""",
    )
    result = load_suites([suite])
    assert result.ok is valid, result.problems
    if not valid:
        [problem] = result.problems
        assert "cases.1.consistency" in problem.message and "distinct" in problem.message
        assert "PRIVATE" not in problem.message
