"""
Keep private files out of git.

What the control plane writes can hold secrets, or only make sense on this
computer. ``git add .`` must not pick it up.
"""

from __future__ import annotations

import fnmatch
import logging
import subprocess
from pathlib import Path

logger = logging.getLogger(__name__)

_TITLE = "# Private files (added by DevOps Control Plane)"


def _is_ignored(path: Path) -> bool:
    """Whether git ignores a file, or would if the folder became a repository."""
    try:
        result = subprocess.run(
            ["git", "check-ignore", "--no-index", "-q", "--", path.name],
            cwd=path.parent, capture_output=True, timeout=5,
        )
        if result.returncode in (0, 1):
            return result.returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        pass  # No git: read the file instead

    ignored = False
    for line in _read(path.parent / ".gitignore").splitlines():
        pattern = line.strip()
        negated = pattern.startswith("!")
        if fnmatch.fnmatchcase(path.name, pattern.removeprefix("!").removeprefix("/")):
            ignored = not negated
    return ignored


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8") if path.is_file() else ""


def ensure_ignored(path: Path) -> bool:
    """Add a private file to the ``.gitignore`` next to it, unless git ignores it already.

    Only this file is added: other rules, and what they leave visible, stay as they are.

    Returns:
        Whether ``.gitignore`` was changed.
    """
    if _is_ignored(path):
        return False
    gitignore = path.parent / ".gitignore"
    content = _read(gitignore).rstrip("\n")
    try:
        if _TITLE not in content:
            content = f"{content}\n\n{_TITLE}" if content else _TITLE
        gitignore.write_text(f"{content}\n/{path.name}\n", encoding="utf-8")
    except OSError as e:
        logger.warning("%s isn't ignored by git: %s", path.name, e)
        return False
    logger.info("Added %s to %s", path.name, gitignore)
    return True


def ignore_contents(folder: Path) -> None:
    """Make git ignore a working folder and everything in it.

    The rule is inside the folder, so the project's ``.gitignore`` isn't touched.
    """
    rule = folder / ".gitignore"
    if folder.is_dir() and not rule.exists():
        try:
            rule.write_text("# Created by DevOps Control Plane\n*\n", encoding="utf-8")
        except OSError as e:
            logger.warning("%s isn't ignored by git: %s", folder, e)
