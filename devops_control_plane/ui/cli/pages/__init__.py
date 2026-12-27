"""
CLI commands for GitHub Pages deployment.

Thin wrappers over ``devops_control_plane.core.services.pages_engine``
and ``devops_control_plane.core.services.pages_builders``.

Sub-modules:
    segments.py — list, add, remove segments
    build.py    — build, merge, deploy, ci, status
    info.py     — builders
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


@click.group()
def pages() -> None:
    """GitHub Pages — build, deploy, and manage page segments."""


from . import build, info, segments  # noqa: E402, F401
