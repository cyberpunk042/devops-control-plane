"""Branch filter of the workflows we generate."""

from __future__ import annotations

from pathlib import Path

import yaml

from devops_control_plane.core.services.git.ops import default_branch


def branch_filter(branch: str) -> str:
    """YAML list with one branch, quoted only when its name needs it."""
    return yaml.safe_dump([branch], default_flow_style=True, width=1000).strip()


def project_branch_filter(project_root: Path | None) -> str:
    """Branch filter for the default branch of a project."""
    return branch_filter(default_branch(project_root) if project_root else "main")
