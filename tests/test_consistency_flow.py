"""Exercise R44 through the CLI, including saved decisions and private evidence."""

import json
import xml.etree.ElementTree as ET
from decimal import Decimal
from pathlib import Path
from unittest.mock import Mock

import pytest
from jsonschema import Draft202012Validator
from ruamel.yaml import YAML

from fda_cli.cli import main
from fda_cli.results import RunResult
from fda_cli.targets import FakeTarget
from fda_cli.targets.base import TargetError

CONFIG = """version: 1
agents:
  sales:
    suites: suite.yaml
    environments:
      local: {workspace_id: workspace, data_agent_id: demo}
"""
STRICT = "gate: {fail_on_inconsistent: true}\n"
SUITE = """version: 1
agent: sales
cases:
  - id: en-a
    question: Revenue?
    tags: [original]
    consistency: {group: annual, language: en}
    expect:
      - numeric:
          scope: {metric: revenue, period: "2025", unit: EUR, locale: en-US}
          value: 78321.50
          abs_tol: 1
  - id: en-b
    question: Total revenue?
    consistency: {group: annual, language: en-US}
    expect:
      - numeric:
          scope: {metric: revenue, period: "2025", unit: EUR, locale: en-US}
          value: 78321.50
          abs_tol: 1
  - id: es-a
    question: ¿Ingresos?
    consistency: {group: annual, language: es-ES}
    expect:
      - numeric:
          scope: {metric: ingresos, period: "2025", unit: EUR, locale: es-ES}
          value: 78321.50
          abs_tol: 1
"""
RUN = ["run", "--agent", "sales", "--env", "local"]
RESULTS = Path("out/results.json")
ANSWERS = {
    "Revenue?": "Revenue 2025 EUR 78,321.50",
    "Total revenue?": "Revenue 2025 EUR 78321.5",
    "¿Ingresos?": "Ingresos 2025 EUR 78.322,50",
}


@pytest.fixture
def project(tmp_path, write, monkeypatch):
    monkeypatch.chdir(tmp_path)
    write("fda-cli.yaml", CONFIG + STRICT)
    write("suite.yaml", SUITE)
    monkeypatch.setattr("fda_cli.auth.make_credential", lambda method: None)

    def install(answers):
        target = FakeTarget(answers)
        monkeypatch.setattr("fda_cli.targets.mcp_remote.McpRemoteTarget", lambda *a, **k: target)
        return target

    return install


@pytest.mark.parametrize("strict", [False, True])
def test_decision_and_replay(project, write, strict, capsys):
    # R44 scenario: Optional consistency gate and compatibility
    # R44 scenario: Private results and replay
    target = project(ANSWERS)
    write("fda-cli.yaml", CONFIG + (STRICT if strict else ""))
    assert main(RUN) == int(strict)
    terminal = capsys.readouterr().out
    assert "Paraphrases · 1 selected pair · matching verdicts 100.0% (1/1)" in terminal
    assert "Translations · 2 selected pairs · matching verdicts 100.0% (2/2)" in terminal
    assert "matching values 0.0% (0/2)" in terminal
    result = RunResult.read(RESULTS)
    assert result.pass_rate == 1 and result.usage.judge_calls == 0
    assert result.gate.passed is not strict
    reason = "inconsistent variants in annual: en-a, en-b, es-a"
    assert result.gate.reasons == ([reason] if strict else [])
    stats = json.loads(RESULTS.read_text("utf8"))["metrics"]["consistency"]
    assert stats == result.metrics["consistency"]
    assert stats["paraphrases"]["value"]["matching"] == 1
    assert stats["translations"]["value"] == {"matching": 0, "pairs": 2, "rate": 0.0}
    rows = Path("out/results.jsonl").read_text("utf8").splitlines()
    assert {row["id"]: row["consistency"] for row in map(json.loads, rows)} == {
        c.id: c.consistency for c in result.cases
    }

    Path("suite.yaml").rename("old-suite.yaml")
    Path("fda-cli.yaml").rename("old-config.yaml")
    for fmt, name in (("md", "report.md"), ("junit", "junit.xml")):
        assert main(["report", str(RESULTS), "--format", fmt, "--out", name]) == 0
        assert Path(name).read_bytes() == (Path("out") / name).read_bytes()
    md, xml = (Path(p).read_text("utf8") for p in ("report.md", "junit.xml"))
    assert "| Translations | 2 | 100.0% (2/2) | 0.0% (0/2) |" in md
    assert (reason in md) is strict
    for output in (terminal, md):
        assert "en-a vs es-a · different values" in output
    for raw in ("78,321", "78.322", "78321", "78322", "Ingresos"):
        assert raw not in terminal + md + xml
    suite = ET.fromstring(xml)
    assert suite.get("failures") == "0"
    properties = suite.findall("./testcase[@name='es-a']/properties/property")
    assert {p.get("name"): p.get("value") for p in properties} == {
        "consistency.group": "annual",
        "consistency.language": "es-ES",
        "consistency.disagrees_with": "en-a, en-b",
    }
    assert main(["report", str(RESULTS), "--details"]) == 0
    assert "78.322,50" in capsys.readouterr().out
    assert len(target.calls) == 3


def test_partial_coverage(project, write, capsys):
    # R44 scenario: Missing coverage and repetitions
    target = project(ANSWERS)
    assert main([*RUN, "--tags", "original"]) == 0
    assert target.calls == ["Revenue?"]
    assert "no selected pair" in capsys.readouterr().out
    write("fda-cli.yaml", CONFIG + STRICT + "run: {max_questions: 1}\n")
    assert main(RUN) == 1
    assert len(target.calls) == 2
    saved = RunResult.read(RESULTS)
    assert saved.gate.reasons == ["budget exhausted: 2 cases not run"]
    assert saved.metrics["consistency"]["translations"]["verdict"]["rate"] is None
    assert "unavailable" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("spanish", "decision", "comparison"),
    [
        ("Agotado", 1, "different"),
        ("Disponible", 0, "match"),
        (TargetError("PRIVATE provider error"), 0, "unavailable"),
    ],
)
def test_text_checks_only_contribute_verdicts(
    project, write, capsys, spanish, decision, comparison
):
    # R44 scenario: Optional consistency gate and compatibility
    # R44 scenario: Private results and replay
    write(
        "suite.yaml",
        """version: 1
agent: sales
cases:
  - id: english
    question: In stock?
    consistency: {group: stock, language: en}
    expect: [{contains: Available}]
  - id: spanish
    question: ¿En stock?
    consistency: {group: stock, language: es}
    expect: [{contains: Disponible}]
""",
    )
    project({"In stock?": "Available", "¿En stock?": spanish})
    assert main(RUN) == decision
    result = RunResult.read(RESULTS)
    stats = result.metrics["consistency"]
    assert stats["groups"][0]["comparisons"][0]["verdict"] == comparison
    assert stats["translations"]["value"]["rate"] is None
    assert "PRIVATE" not in capsys.readouterr().out
    for path in ("out/report.md", "out/junit.xml"):
        assert "PRIVATE" not in Path(path).read_text("utf8")


def test_individual_regression_after_group_rename(project, write):
    # R44 scenario: Optional consistency gate and compatibility
    project(ANSWERS)
    write("fda-cli.yaml", CONFIG)
    assert main([*RUN, "--out", "before"]) == 0
    write("suite.yaml", SUITE.replace("group: annual", "group: fiscal"))
    project({**ANSWERS, "¿Ingresos?": "Ingresos 2025 EUR 100"})
    assert main([*RUN, "--baseline", "before/results.json"]) == 1
    saved = RunResult.read(RESULTS)
    assert saved.gate.regressions == ["es-a"]
    assert saved.metrics["consistency"]["translations"]["verdict"]["matching"] == 0


def test_reuse_frozen_query(project, write, monkeypatch):
    # R44 scenario: Optional consistency gate and compatibility
    write(
        "suite.yaml",
        SUITE.replace("metric: ingresos", "metric: revenue").replace(
            "value: 78321.50", "reference: {source: warehouse, selection: query}"
        ),
    )
    write(
        "catalog.yaml",
        """version: 1
agent: sales
environment: local
identity: reader
visibility: market
queries:
  warehouse:
    language: sql
    server: example.datawarehouse.fabric.microsoft.com
    database: Warehouse
    query: SELECT SUM(Total) FROM dbo.Orders WHERE YearId = 2025
    scope: {metric: revenue, period: "2025", unit: EUR}
""",
    )
    read = Mock(return_value=Decimal("78321.50"))
    monkeypatch.setattr("fda_cli.fabric.sql_reference.read_sql", read)
    target = project({**ANSWERS, "¿Ingresos?": "Revenue 2025 EUR 78.321,50"})
    assert main([*RUN, "--reference-queries", "catalog.yaml"]) == 0
    read.assert_called_once()
    assert len(target.calls) == 3
    result = RunResult.read(RESULTS)
    assert result.metrics["consistency"]["translations"]["value"]["matching"] == 2
    assert result.pass_rate == 1


def test_documented_example(project, monkeypatch):
    # R44 scenario: Distinct answers within tolerance
    root = Path(__file__).resolve().parents[1]
    example = root / "examples/consistency"
    schema = json.loads((root / "schema/suite.v1.json").read_text("utf8"))
    suite = YAML(typ="safe").load(example / "suite.yaml")
    Draft202012Validator(schema).validate(suite)
    monkeypatch.setenv("FDA_CLI_WORKSPACE_ID", "workspace")
    monkeypatch.setenv("FDA_CLI_SALES_AGENT_ID", "demo")
    answers = ["Revenue 2025 EUR 100", "Revenue 2025 EUR 100.00", "Ingresos 2025 EUR 101,00"]
    project({c["question"]: a for c, a in zip(suite["cases"], answers, strict=True)})
    config = ["--config", str(example / "fda-cli.yaml")]
    assert main(["validate", *config]) == 0
    assert main([*RUN, *config]) == 1
    assert RunResult.read(RESULTS).pass_rate == 1
    md = Path("out/report.md").read_text("utf8")
    assert "| Paraphrases | 1 | 100.0% (1/1) | 100.0% (1/1) |" in md
    assert "| Translations | 2 | 100.0% (2/2) | 0.0% (0/2) |" in md
