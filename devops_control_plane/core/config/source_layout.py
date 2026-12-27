"""Where a project keeps its source code."""

from __future__ import annotations

from pathlib import Path

# Top-level packages that are not the project itself
_SUPPORT_DIRS = frozenset({"tests", "test", "docs", "scripts", "examples"})


def source_dir(project_root: Path | None) -> str:
    """Return the top-level folder that holds the project's code.

    ``src`` when it contains files, otherwise the only top-level Python
    package.  Falls back to ``src`` when neither settles it.
    """
    if project_root is None or _has_files(project_root / "src"):
        return "src"
    try:
        packages = [
            entry.name
            for entry in project_root.iterdir()
            if entry.name not in _SUPPORT_DIRS
            and not entry.name.startswith(".")
            and (entry / "__init__.py").is_file()
        ]
    except OSError:
        return "src"
    return packages[0] if len(packages) == 1 else "src"


def code_path(project_root: Path | None) -> str:
    """Path for a tool that checks the code: ``src/``, or ``.`` without such a folder."""
    source = source_dir(project_root)
    if project_root is not None and not (project_root / source).is_dir():
        return "."
    return f"{source}/"


def _has_files(folder: Path) -> bool:
    """Whether *folder* holds any file, ignoring leftover bytecode."""
    return any(
        path.is_file() for path in folder.rglob("*") if "__pycache__" not in path.parts
    )
