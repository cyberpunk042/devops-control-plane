"""Where publishers find their credentials."""

from __future__ import annotations

import os
from pathlib import Path

from devops_control_plane.core.services import dotenv

_ENV_FILES = (".env", ".env.production")


def find_token(project_root: Path, name: str) -> str:
    """A token from the environment, or else from the project's .env files."""
    if value := os.environ.get(name, ""):
        return value
    for file in _ENV_FILES:
        try:
            if value := dotenv.read(project_root / file).get(name, ""):
                return value
        except (OSError, UnicodeDecodeError):
            continue
    return ""


def npm_is_signed_in() -> bool:
    """Whether npm has a token of its own, in ~/.npmrc."""
    try:
        return "_authToken" in (Path.home() / ".npmrc").read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return False


def cargo_is_signed_in() -> bool:
    """Whether "cargo login" was used."""
    home = Path(os.environ.get("CARGO_HOME") or Path.home() / ".cargo")
    return (home / "credentials.toml").is_file() or (home / "credentials").is_file()


def gem_is_signed_in() -> bool:
    """Whether "gem signin" was used. Its file moved in recent versions."""
    data = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    return any(path.is_file() for path in (
        Path.home() / ".gem" / "credentials", data / "gem" / "credentials",
    ))
