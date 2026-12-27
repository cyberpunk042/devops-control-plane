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
