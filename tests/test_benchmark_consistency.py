"""Export opt-in consistency groups from independently reviewed benchmark candidates."""

from pathlib import Path

import pytest
from ruamel.yaml import YAML

from fda_cli.cli import main
from fda_cli.suite.loader import load_suites

MATERIAL = """version: 1
agent: sales
requests:
  - id: orders
    revision: first
    scope: {metric: orders}
evidence:
  - source: Private report
    revision: first
    scope: {metric: orders}
    value: 48217
  - source: Revised report
    revision: second
    scope: {metric: orders}
    value: 48217
"""
DRAFT = Path("draft.yaml")
SUITE = Path("suite.yaml")


@pytest.fixture(autouse=True)
def prepare(write, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    write("orders.yaml", MATERIAL)
    assert main(["benchmark", "draft", "orders.yaml", "--out", str(DRAFT)]) == 0


def approve(*ids):
    for case_id in ids:
        assert main(["benchmark", "review", str(DRAFT), "--approve", case_id]) == 0


def export(*options, path=SUITE):
    return main(["benchmark", "export", str(DRAFT), "--out", str(path), *options])


def test_group_approved_pair_only_on_request():
    # R44 scenario: Reviewed benchmark export
    approve("orders-alt", "orders")
    before = DRAFT.read_bytes()
    assert export(path="plain.yaml") == 0
    assert "consistency" not in Path("plain.yaml").read_text("utf8")
    assert export("--group-paraphrases", "en-US") == 0
    assert main(["validate", str(SUITE)]) == 0
    first, second = load_suites([SUITE]).cases
    assert first.consistency == second.consistency
    assert first.consistency.model_dump() == {"group": "orders", "language": "en-US"}
    assert first.expect == second.expect
    assert DRAFT.read_bytes() == before
    assert "Private report" not in SUITE.read_text("utf8")


@pytest.mark.parametrize("language", ["", "en_US", "invalid-language", "en-"])
def test_language_required_even_for_lone_approval(language):
    # R44 scenario: Reviewed benchmark export
    approve("orders-alt")
    assert export("--group-paraphrases", language) == 2
    assert not SUITE.exists()
    assert export("--group-paraphrases", "en") == 0
    [single] = load_suites([SUITE]).cases
    assert single.id == "orders-alt" and single.consistency is None


@pytest.mark.parametrize("change", ["question", "tolerance", "revision"])
def test_incompatible_reviewed_pair(change, capsys):
    # R44 scenario: Reviewed benchmark export
    data = YAML().load(DRAFT)
    original, alternate = data["candidates"]
    if change == "question":
        alternate["question"] = original["question"].upper()
    elif change == "tolerance":
        alternate["numeric"]["abs_tol"] = 1
    else:
        alternate["revision"] = "second"
    YAML().dump(data, DRAFT)
    approve("orders", "orders-alt")
    before = DRAFT.read_bytes()
    assert export("--group-paraphrases", "en") == 2
    err = capsys.readouterr().err
    assert "orders-alt" in err and "48217" not in err and "Private report" not in err
    assert not SUITE.exists() and DRAFT.read_bytes() == before
    assert export() == 0


def test_edited_case_needs_fresh_approval():
    # R44 scenario: Reviewed benchmark export
    approve("orders", "orders-alt")
    data = YAML().load(DRAFT)
    data["candidates"][1]["question"] = "How many orders were reported?"
    YAML().dump(data, DRAFT)
    assert export("--group-paraphrases", "en") == 0
    [case] = load_suites([SUITE]).cases
    assert case.id == "orders" and case.consistency is None


def test_adjacent_id_suffixes_are_disjoint():
    # R44 scenario: Reviewed benchmark export
    data = YAML().load(DRAFT)
    original, alternate = data["candidates"]
    data["candidates"] = [
        {**alternate, "id": "orders-alt-alt-alt"},
        alternate,
        {**original, "id": "orders-alt-alt"},
        original,
    ]
    YAML().dump(data, DRAFT)
    approve("orders-alt", "orders-alt-alt")
    assert export("--group-paraphrases", "en", path="singles.yaml") == 0
    assert "consistency" not in Path("singles.yaml").read_text("utf8")
    approve("orders", "orders-alt-alt-alt")
    assert export("--group-paraphrases", "en") == 0
    cases = load_suites([SUITE]).cases
    assert {c.id: c.consistency.group for c in cases} == {
        "orders": "orders",
        "orders-alt": "orders",
        "orders-alt-alt": "orders-alt-alt",
        "orders-alt-alt-alt": "orders-alt-alt",
    }
