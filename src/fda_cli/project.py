"""Create a minimal, offline starter suite from the installed package (R39)."""

from __future__ import annotations

from importlib.resources import files
from pathlib import Path

from fda_cli.config import ConfigError

_TEMPLATES = {
    ".env.example": "env.example",
    "fda-cli.yaml": "fda-cli.yaml",
    "tests/agents/sales/core.yaml": "core.yaml",
}


def init_project(directory: Path) -> None:
    """Preflight every destination, then create files exclusively."""
    resources = files("fda_cli").joinpath("templates")
    created: list[Path] = []
    try:
        for relative in _TEMPLATES:
            path = directory / relative
            if path.exists() or path.is_symlink():
                raise ConfigError(f"{path} already exists. Choose a new project directory.")
            for parent in Path(relative).parents:
                folder = directory / parent
                if folder.is_symlink() or (folder.exists() and not folder.is_dir()):
                    raise ConfigError(f"{folder} conflicts with the project directory.")

        for relative, template in _TEMPLATES.items():
            path = directory / relative
            content = resources.joinpath(template).read_text(encoding="utf-8")
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("x", encoding="utf-8", newline="\n") as stream:
                created.append(path)
                stream.write(content)
    except OSError as exc:
        for path in reversed(created):
            path.unlink(missing_ok=True)
        raise ConfigError(f"cannot initialise project at {directory}: {exc}") from exc
