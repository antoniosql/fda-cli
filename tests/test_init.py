"""Exercise the same starter project through the console script and CLI API."""

import os
import shutil
import subprocess
import sysconfig
from pathlib import Path

import pytest
from dotenv import dotenv_values

from fda_cli import exit_codes
from fda_cli.cli import main
from fda_cli.results import RunResult
from fda_cli.suite.loader import load_suites
from fda_cli.targets import FakeTarget

SUITE = "tests/agents/sales/core.yaml"
FILES = (".env.example", "fda-cli.yaml", SUITE)


def test_init_and_first_evaluation(tmp_path, monkeypatch, capsys):
    # R39 scenario: First project
    monkeypatch.chdir(tmp_path)
    for key in ("WORKSPACE_ID", "SALES_AGENT_ID", "JUDGE_MODEL", "JUDGE_ENDPOINT"):
        monkeypatch.delenv(f"FDA_CLI_{key}", raising=False)
    monkeypatch.setenv("FDA_CLI_JUDGE_API_KEY", "PRIVATE")
    methods = []
    monkeypatch.setattr("fda_cli.auth.make_credential", methods.append)
    monkeypatch.setattr("fda_cli.cli._build_judge", lambda *_: pytest.fail("unexpected judge"))

    assert main(["init"]) == exit_codes.OK
    output = capsys.readouterr().out
    assert "fda-cli validate" in output and "fda-cli run" in output
    assert {p.relative_to(tmp_path).as_posix() for p in tmp_path.rglob("*") if p.is_file()} == set(
        FILES
    )
    assert "PRIVATE" not in output + "".join(Path(f).read_text("utf8") for f in FILES)
    settings = dotenv_values(".env.example", interpolate=False)
    assert settings["FDA_CLI_WORKSPACE_ID"] == settings["FDA_CLI_SALES_AGENT_ID"] == ""
    assert main(["validate"]) == exit_codes.OK
    assert not methods

    [case] = load_suites([Path(SUITE)], tags=["kpi"]).cases
    assert case.repeat == 1 and not case.needs_judge
    target = FakeTarget({case.question: "Revenue in 2025 was 1060 EUR."})

    def connect(url, credential, **kwargs):
        assert url.endswith("/workspaces/lab/dataagents/demo/agent")
        return target

    monkeypatch.setattr("fda_cli.targets.mcp_remote.McpRemoteTarget", connect)
    Path(".env").write_text("FDA_CLI_WORKSPACE_ID=lab\nFDA_CLI_SALES_AGENT_ID=demo\n", "utf8")
    assert main(["run", "--env-file", ".env", "--agent", "sales", "--env", "local"]) == 0
    result = RunResult.read(Path("out/results.json"))
    assert methods == ["cli"] and target.calls == [case.question]
    assert result.count("pass") == 1 and result.usage.judge_calls == 0


def test_existing_settings_and_unrelated_files_survive_init(tmp_path, write, capsys):
    # R39 scenario: First project
    env = write(".env", "PRIVATE=keep\n")
    readme = write("README.md", "My project")
    assert main(["init", str(tmp_path)]) == exit_codes.OK
    assert env.read_text("utf8") == "PRIVATE=keep\n"
    assert readme.read_text("utf8") == "My project"
    assert "PRIVATE" not in capsys.readouterr().out
    assert all((tmp_path / name).is_file() for name in FILES)


@pytest.mark.parametrize("conflict", [*FILES, "tests", "tests/agents", "tests/agents/sales"])
def test_collision_preserves_all_files(tmp_path, write, capsys, conflict):
    # R39 scenario: Existing files
    env = write(".env", "PRIVATE=keep\n")
    existing = write(conflict, "PRIVATE original")
    before = {p: p.read_bytes() for p in (env, existing)}
    assert main(["init", str(tmp_path)]) == exit_codes.CONFIG_ERROR
    captured = capsys.readouterr()
    assert Path(conflict).name in captured.err
    assert "PRIVATE" not in captured.err + captured.out
    assert {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()} == before


def test_late_collision_leaves_other_writers_files_intact(tmp_path, monkeypatch):
    # R39 scenario: Existing files
    original_open = Path.open
    destination = tmp_path / SUITE

    def open_after_other_writer(path, *args, **kwargs):
        if path == destination and not path.exists():
            with original_open(path, "x", encoding="utf-8") as other:
                other.write("concurrent edit")
        return original_open(path, *args, **kwargs)

    monkeypatch.setattr(Path, "open", open_after_other_writer)
    assert main(["init", str(tmp_path)]) == exit_codes.CONFIG_ERROR
    assert destination.read_text("utf8") == "concurrent edit"
    assert not (tmp_path / ".env.example").exists()
    assert not (tmp_path / "fda-cli.yaml").exists()


def test_installed_init_outside_checkout(tmp_path):
    # R39 scenario: Installed wheel
    script = shutil.which("fda-cli", path=sysconfig.get_path("scripts")) or shutil.which("fda-cli")
    assert script, "Install the package before testing the console command"
    env = {
        k: v for k, v in os.environ.items() if k != "PYTHONPATH" and not k.startswith("FDA_CLI_")
    }
    project = tmp_path / "new project"
    for cwd, args in [(tmp_path, ["init", project.name]), (project, ["validate"])]:
        result = subprocess.run(
            [script, *args], cwd=cwd, env=env, text=True, capture_output=True, timeout=30
        )
        assert result.returncode == exit_codes.OK, result.stderr
        assert all((project / name).is_file() for name in FILES)
