import pytest

from fda_cli.cli import main

SUITE = """version: 1
agent: sales
cases:
  - id: count
    question: Count all orders.
    expect:
"""


@pytest.fixture(params=["validate", "run"])
def command(request, write, tmp_path, monkeypatch):
    # R1 scenario: Validation without Fabric
    def offline(*args, **kwargs):
        pytest.fail("invalid assertions must be rejected before contacting Fabric or a judge")

    monkeypatch.setattr("fda_cli.auth.make_credential", offline)
    monkeypatch.setattr("fda_cli.targets.mcp_remote.McpRemoteTarget", offline)
    monkeypatch.setattr("fda_cli.cli._build_judge", offline)
    monkeypatch.chdir(tmp_path)
    write(
        "fda-cli.yaml",
        """version: 1
agents:
  sales:
    suites: orders.yaml
    environments:
      local: {workspace_id: demo, data_agent_id: demo}
judge: {endpoint: https://judge.example.invalid/responses, model: demo}
""",
    )
    if request.param == "run":
        return ["run", "--agent", "sales", "--env", "local"]
    return ["validate"]


@pytest.mark.parametrize(
    ("assertion", "line", "field"),
    [
        ("      - regex: '['\n", 7, "regex"),
        ("      - regex: 'a{99999999999}'\n", 7, "regex"),
        ("      - regex:\n          pattern: '('\n", 8, "regex.pattern"),
    ],
    ids=["shorthand", "overflow", "pattern"],
)
def test_invalid_regex(command, write, capsys, assertion, line, field):
    # R1 scenario: Invalid regular expression
    write("orders.yaml", SUITE + assertion)
    assert main(command) == 2
    error = capsys.readouterr().err
    assert f"orders.yaml:{line}:" in error and field in error


@pytest.mark.parametrize(
    ("prompt", "missing"),
    [
        ("{expected_answer} {actual_answer}", ["{query}"]),
        ("{query} {actual_answer}", ["{expected_answer}"]),
        ("{query} {expected_answer}", ["{actual_answer}"]),
        ("", ["{query}", "{expected_answer}", "{actual_answer}"]),
    ],
    ids=["no-query", "no-expected", "no-actual", "empty"],
)
def test_invalid_custom_prompt(command, write, capsys, prompt, missing):
    # R10 scenario: Invalid custom prompt
    write(
        "orders.yaml",
        SUITE
        + "      - llm_judge:\n"
        + "          expected_answer: PRIVATE\n"
        + f"          prompt: '{prompt}'\n",
    )
    assert main(command) == 2
    error = capsys.readouterr().err
    assert "orders.yaml:9:" in error and "llm_judge.prompt" in error
    assert all(placeholder in error for placeholder in missing)
    assert "PRIVATE" not in error


def test_valid_patterns_and_custom_prompt(write):
    # R1 scenario: Validation without Fabric
    suite = write(
        "orders.yaml",
        SUITE
        + r"""      - regex: '^\d+\b'
      - regex: {pattern: '(?i)orders'}
      - llm_judge:
          expected_answer: "19 orders"
          prompt: 'Question {query}, expected {expected_answer}, actual {actual_answer}'
""",
    )
    assert main(["validate", str(suite), "--config", "missing.yaml"]) == 0
