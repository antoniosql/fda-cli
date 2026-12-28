"""Time a single reviewer's benchmark preparation session offline (R41)."""

from __future__ import annotations

import time
from pathlib import Path

from fda_cli import exit_codes
from fda_cli.benchmark import _create
from fda_cli.config import ConfigError
from fda_cli.suite.benchmark_pilot import OWNER_PHASES, PHASES


def _record() -> dict[str, float]:
    seconds = dict.fromkeys(PHASES, 0.0)
    active = "pause"
    started = 0.0
    print("Enter a phase and press Enter to start or switch. Include work on rejected drafts.")
    print("Phases · " + ", ".join(PHASES))
    print("Use pause to stop counting, finish to save or cancel to discard.")
    while True:
        command = input(f"[{active}] > ").strip().lower()
        if command == "cancel":
            raise ConfigError("benchmark timer cancelled")
        if command not in seconds and command not in ("pause", "finish"):
            print("Unknown command. Timer unchanged.")
            continue
        now = time.monotonic()
        if active != "pause":
            seconds[active] += now - started
        if command == "finish":
            break
        active, started = command, now
    return {phase: round(duration / 60, 9) for phase, duration in seconds.items()}


def run_timer(path: Path) -> int:
    """Write the session only after an explicit finish with active owner time."""
    if path.exists() or path.is_symlink():
        raise ConfigError("benchmark timer needs a new output file")
    try:
        minutes = _record()
    except (EOFError, KeyboardInterrupt, OSError):
        raise ConfigError("benchmark timer cancelled") from None
    owner = sum(minutes[phase] for phase in OWNER_PHASES)
    if not owner:
        raise ConfigError("benchmark timer requires active owner time")
    text = "".join(f"{phase}: {value:.9f}\n" for phase, value in minutes.items())
    try:
        _create(path, text)
    except ConfigError:
        raise ConfigError("cannot save minutes, choose a new output file") from None
    print(f"Saved session · {owner:.2f} active owner minutes")
    return exit_codes.OK
