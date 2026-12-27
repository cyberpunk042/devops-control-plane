"""
CLI commands for Terraform integration.

Thin wrappers over ``devops_control_plane.core.services.terraform.ops``.

Sub-modules:
    detect.py   — terraform status
    observe.py  — validate, plan, state, workspaces
    generate.py — scaffolding generation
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


@click.group("terraform")
def terraform() -> None:
    """Terraform — IaC status, validate, plan, state, and generation."""


from . import detect, generate, observe  # noqa: E402, F401
