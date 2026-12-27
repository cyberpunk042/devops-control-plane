"""
Init use case — create project.yml from what is in the folder.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from devops_control_plane.core.config.loader import PROJECT_CONFIG_FILE, find_project_file
from devops_control_plane.core.config.stack_loader import discover_stacks
from devops_control_plane.core.models.module import Module
from devops_control_plane.core.services.config_ops import save_config
from devops_control_plane.core.services.detection import discover_modules
from devops_control_plane.core.services.git.auth import get_web_url


@dataclass
class InitPlan:
    """What ``project.yml`` would contain."""

    root: Path
    name: str
    repository: str = ""
    modules: list[Module] = field(default_factory=list)
    parent: Path | None = None  # project this folder is already a part of

    @property
    def path(self) -> Path:
        return self.root / PROJECT_CONFIG_FILE

    def config(self) -> dict[str, Any]:
        """The contents of the file."""
        config: dict[str, Any] = {"name": self.name}
        if self.repository:
            config["repository"] = self.repository
        config["modules"] = [
            {"name": m.name, "path": m.path, "domain": m.domain, "stack": m.effective_stack}
            for m in self.modules
        ]
        return config


def plan_init(root: Path, name: str = "") -> InitPlan:
    """Look at a folder, without writing anything.

    Raises:
        FileExistsError: The folder already has a project.yml.
    """
    root = root.resolve()
    if (root / PROJECT_CONFIG_FILE).exists():
        raise FileExistsError(f"{PROJECT_CONFIG_FILE} already exists in {root}")
    parent = find_project_file(root)
    return InitPlan(
        root=root,
        name=name.strip() or root.name or "project",
        repository=get_web_url(root),
        modules=discover_modules(root, discover_stacks()),
        parent=parent.parent if parent else None,
    )


def write_project(plan: InitPlan) -> dict:
    """Write project.yml.

    Returns:
        {"ok": True, "path": "..."} or {"error": "..."}.
    """
    return save_config(plan.root, plan.config(), config_path=plan.path)
