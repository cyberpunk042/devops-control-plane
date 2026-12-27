"""
Detection use case — orchestrate module discovery.

Ties together config loading, stack discovery, detection service,
and state persistence.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import UTC
from pathlib import Path

from devops_control_plane.core.config.loader import (
    NO_PROJECT,
    ConfigError,
    find_project_file,
    load_project,
)
from devops_control_plane.core.config.stack_loader import discover_stacks
from devops_control_plane.core.models.project import Project
from devops_control_plane.core.persistence.state_file import (
    default_state_path,
    load_state,
    save_state,
)
from devops_control_plane.core.services.detection import (
    DetectionResult,
    detect_modules,
    discover_modules,
)

logger = logging.getLogger(__name__)


@dataclass
class DetectResult:
    """Result of the detect use case."""

    detection: DetectionResult | None = None
    project: Project | None = None
    project_root: Path | None = None
    stacks_loaded: int = 0
    state_saved: bool = False
    error: str | None = None

    def to_dict(self) -> dict:
        result: dict = {}
        if self.error:
            result["error"] = self.error
            return result

        result["project_name"] = self.project.name if self.project else ""
        result["project_root"] = str(self.project_root)
        result["stacks_loaded"] = self.stacks_loaded
        result["state_saved"] = self.state_saved

        if self.detection:
            result["detection"] = self.detection.to_dict()

        return result


def run_detect(
    config_path: Path | None = None,
    stacks_dir: Path | None = None,
    save: bool = True,
    fallback_root: Path | None = None,
) -> DetectResult:
    """Run module detection on the project.

    Modules found in the project but missing from project.yml are returned
    in ``detection.extra_detections``.

    Args:
        config_path: Optional explicit path to project.yml.
        stacks_dir: Optional override for stacks directory.
        save: Whether to save detection results to state file.
        fallback_root: Project folder to scan when there is no project.yml yet.
            Nothing is saved in that case.

    Returns:
        DetectResult with detection findings.
    """
    result = DetectResult()

    # Load project config
    try:
        if config_path is None:
            config_path = (
                fallback_root / "project.yml" if fallback_root else find_project_file()
            )
        if config_path is None or (fallback_root and not config_path.is_file()):
            if fallback_root is None:
                result.error = NO_PROJECT
                return result
            stacks = discover_stacks(stacks_dir)
            result.stacks_loaded = len(stacks)
            result.project_root = fallback_root.resolve()
            result.detection = DetectionResult(
                extra_detections=discover_modules(result.project_root, stacks),
            )
            return result

        project = load_project(config_path)
        result.project = project
        result.project_root = config_path.parent.resolve()

    except ConfigError as e:
        result.error = str(e)
        return result

    project_root = result.project_root
    assert project_root is not None

    # Discover stacks
    stacks = discover_stacks(stacks_dir)
    result.stacks_loaded = len(stacks)

    # Run detection
    detection = detect_modules(project, project_root, stacks)
    detection.extra_detections = discover_modules(project_root, stacks, project.modules)
    result.detection = detection

    # Persist to state
    if save:
        state_path = default_state_path(project_root)
        state = load_state(state_path)
        state.project_name = project.name

        from datetime import datetime

        state.last_detection_at = datetime.now(UTC).isoformat()

        for module in detection.modules:
            state.set_module_state(
                module.name,
                detected=module.detected,
                stack=module.effective_stack,
                version=module.version,
            )

        save_state(state, state_path)
        result.state_saved = True

    return result
