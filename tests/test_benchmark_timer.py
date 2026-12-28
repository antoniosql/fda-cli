"""Scripted activity changes for the R41 benchmark timer."""

from types import SimpleNamespace

import pytest
from ruamel.yaml import YAML

from fda_cli import benchmark_timer
from fda_cli.config import ConfigError


def _script(monkeypatch, commands):
    events = iter(commands)
    prompts = []
    elapsed = 0.0

    def read(prompt):
        nonlocal elapsed
        prompts.append(prompt)
        elapsed, command = next(events)
        if isinstance(command, BaseException):
            raise command
        return command

    monkeypatch.setattr("builtins.input", read)
    monkeypatch.setattr(benchmark_timer, "time", SimpleNamespace(monotonic=lambda: elapsed))
    return prompts


def test_time_switches_pauses_and_repeated_phases(tmp_path, monkeypatch, capsys):
    # R41 scenario: Time active work
    prompts = _script(
        monkeypatch,
        [
            (100, " preparation "),
            (160, "drafting"),
            (190, "PRIVATE invalid input"),
            (220, "pause"),
            (340, "pause"),
            (460, "model_wait"),
            (490, "engineering"),
            (505, "Verification"),
            (625, "drafting"),
            (655, "drafting"),
            (685, "corrections"),
            (686, "finish"),
        ],
    )
    path = tmp_path / "PRIVATE" / "session.yaml"
    assert benchmark_timer.run_timer(path) == 0
    assert "pause" in prompts[0] and "drafting" in prompts[2] and prompts[2] == prompts[3]
    assert "corrections" in prompts[-1]
    assert YAML(typ="safe").load(path) == pytest.approx(
        {
            "preparation": 1,
            "drafting": 2,
            "verification": 2,
            "corrections": 1 / 60,
            "model_wait": 0.5,
            "engineering": 0.25,
        }
    )
    output = capsys.readouterr()
    assert "5.02 active owner minutes" in output.out
    assert "PRIVATE" not in output.out + output.err


@pytest.mark.parametrize("stop", ["cancel", EOFError(), KeyboardInterrupt(), OSError("PRIVATE")])
def test_cancel_before_saving(stop, tmp_path, monkeypatch):
    # R41 scenario: Time active work
    _script(monkeypatch, [(0, "preparation"), (60, "drafting"), (90, stop)])
    path = tmp_path / "session.yaml"
    with pytest.raises(ConfigError, match=r"^benchmark timer cancelled$"):
        benchmark_timer.run_timer(path)
    assert not path.exists()


@pytest.mark.parametrize("phase", ["pause", "engineering", "model_wait"])
def test_owner_time_required(phase, tmp_path, monkeypatch):
    # R41 scenario: Time active work
    _script(monkeypatch, [(0, phase), (60, "finish")])
    path = tmp_path / "session.yaml"
    with pytest.raises(ConfigError, match="active owner time"):
        benchmark_timer.run_timer(path)
    assert not path.exists()


def test_existing_destination_rejected_before_timing(write, monkeypatch):
    # R41 scenario: Time active work
    path = write("PRIVATE.yaml", "original")
    _script(monkeypatch, [])
    with pytest.raises(ConfigError, match="new output file") as error:
        benchmark_timer.run_timer(path)
    assert "PRIVATE" not in str(error.value)
    assert path.read_text("utf8") == "original"


def test_destination_created_during_session_is_preserved(tmp_path, monkeypatch):
    # R41 scenario: Time active work
    path = tmp_path / "PRIVATE.yaml"
    script = [(0, "verification"), (60, "finish")]
    _script(monkeypatch, script)
    create = benchmark_timer._create

    def occupied(out, text):
        out.write_text("original", encoding="utf8")
        create(out, text)

    monkeypatch.setattr(benchmark_timer, "_create", occupied)
    with pytest.raises(ConfigError, match="new output file") as error:
        benchmark_timer.run_timer(path)
    assert "PRIVATE" not in str(error.value)
    assert path.read_text("utf8") == "original"
