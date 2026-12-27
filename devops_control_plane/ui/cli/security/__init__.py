"""
CLI commands for Security operations.

Thin wrappers over ``devops_control_plane.core.services.security_ops``.

Sub-modules:
    detect.py   — scan, sensitive files
    observe.py  — gitignore analysis, posture
    generate.py — gitignore generation
"""

from __future__ import annotations

from pathlib import Path

import click


def _resolve_project_root(ctx: click.Context) -> Path:
    """Resolve project root from context or CWD."""
    config_path: Path | None = ctx.obj.get("config_path")
    if config_path is None:
        from devops_control_plane.core.config.loader import find_project_file

        config_path = find_project_file()
    return config_path.parent.resolve() if config_path else Path.cwd()


def _detect_stack_names(project_root: Path) -> list[str]:
    """Detect programming stacks in the project for .gitignore generation."""
    try:
        from devops_control_plane.core.config.loader import load_project
        from devops_control_plane.core.config.stack_loader import discover_stacks
        from devops_control_plane.core.services.detection import detect_modules

        project = load_project(project_root / "project.yml")
        detection = detect_modules(project, project_root, discover_stacks())
        return sorted({m.effective_stack for m in detection.modules if m.effective_stack})
    except Exception:
        return []


@click.group()
def security() -> None:
    """Security — secret scanning, .gitignore management, posture analysis."""


from . import detect, generate, observe  # noqa: E402, F401
