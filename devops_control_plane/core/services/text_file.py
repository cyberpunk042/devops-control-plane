"""Replace a text file that people also edit by hand."""

from __future__ import annotations

import os
from pathlib import Path


def read_text(path: Path) -> str:
    """The text of a file, with its line endings as they are."""
    with path.open(encoding="utf-8", newline="") as file:
        return file.read()


def replace_text(path: Path, text: str) -> None:
    """Write a file in one step: it's never seen half written.

    The file keeps its permissions, and a link stays a link.
    """
    target = path.resolve()
    temporary = target.with_name(f".{target.name}.{os.getpid()}.tmp")
    try:
        with temporary.open("w", encoding="utf-8", newline="") as file:
            file.write(text)
        if target.exists():
            temporary.chmod(target.stat().st_mode & 0o777)
        temporary.replace(target)
    finally:
        temporary.unlink(missing_ok=True)
