"""Console entry point and explicit invocation-scoped settings."""

import os
import shutil
import subprocess
import sysconfig

import pytest

from fda_cli import __version__, exit_codes
from fda_cli.cli import main


def test_installed_command(tmp_path, write):
    # R31 scenario: Installed command
    scripts = sysconfig.get_path("scripts")
    launcher = shutil.which("fda-cli", path=scripts) or shutil.which("fda-cli")
    assert launcher, "Install the package before running the console script test"
    write(
        "suite.yaml",
        "version: 1\nagent: sales\ncases:\n"
        "- id: demo\n  question: Count?\n  expect: [{numeric: 1}]\n",
    )
    env = os.environ.copy()
    env.pop("PYTHONPATH", None)
    for args, expected in [
        (["--version"], f"fda-cli {__version__}"),
        (["validate", "suite.yaml"], "OK: 1 case in 1 file"),
    ]:
        result = subprocess.run(
            [launcher, *args], cwd=tmp_path, env=env, text=True, capture_output=True, timeout=30
        )
        assert result.returncode == 0, result.stderr
        assert expected in result.stdout


@pytest.mark.parametrize(
    "command",
    [
        ["validate"],
        ["run", "--agent", "sales", "--env", "lab"],
        ["calibrate", "review.yaml"],
        ["baseline", "update", "--from", "results.json"],
    ],
)
def test_explicit_settings(command, tmp_path, write, monkeypatch, capsys):
    # R31 scenario: Explicit settings
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("TEST_FROM_SHELL", "shell")
    monkeypatch.delenv("TEST_FROM_FILE", raising=False)
    write(".env", "TEST_FROM_FILE=implicit\n")
    write("chosen.env", "\ufeffTEST_FROM_SHELL=file\nTEST_FROM_FILE='private # value'\n")
    observed = []

    def observe(args):
        observed.append((os.environ["TEST_FROM_SHELL"], os.getenv("TEST_FROM_FILE")))
        return exit_codes.OK

    name = "baseline_update" if command[0] == "baseline" else command[0]
    monkeypatch.setattr(f"fda_cli.cli.cmd_{name}", observe)
    option = ["--env-file", "chosen.env"]
    assert main([*option, *command]) == exit_codes.OK
    assert main(command) == exit_codes.OK
    assert main([*command, *option]) == exit_codes.OK
    assert observed == [("shell", "private # value"), ("shell", None), ("shell", "private # value")]
    assert os.environ["TEST_FROM_SHELL"] == "shell" and "TEST_FROM_FILE" not in os.environ
    captured = capsys.readouterr()
    assert "private" not in captured.out + captured.err


def test_environment_errors(tmp_path, monkeypatch, capsys):
    # R31 scenario: Explicit settings
    monkeypatch.delenv("TEST_FROM_FILE", raising=False)
    path = tmp_path / "settings.env"
    for content in [None, b"secret=PRIVATE\xff", b"secret='PRIVATE", b"secret=PRIVATE\x00"]:
        if content is not None:
            path.write_bytes(b"TEST_FROM_FILE=temp\n" + content)
        assert main(["validate", "--env-file", str(path)]) == exit_codes.CONFIG_ERROR
        captured = capsys.readouterr()
        assert "settings.env" in captured.err
        assert "PRIVATE" not in captured.out + captured.err
        assert "TEST_FROM_FILE" not in os.environ
