"""API status — project status, detection, automation, health, capabilities."""

from __future__ import annotations

import logging
import threading
from pathlib import Path

from flask import current_app, jsonify, request

from devops_control_plane.ui.web.helpers import project_root as _project_root

from . import api_bp

logger = logging.getLogger(__name__)

# Two runs at once in the same folders would get in each other's way
_run_lock = threading.Lock()


def _config_path() -> Path | None:
    p = current_app.config.get("CONFIG_PATH")
    return Path(p) if p else None


@api_bp.route("/status")
def api_status():  # type: ignore[no-untyped-def]
    """Project status overview."""
    from devops_control_plane.core.use_cases.status import get_status

    config_path = _config_path()
    result = get_status(config_path=config_path)

    if result.error:
        return jsonify({"error": result.error}), 404

    return jsonify(result.to_dict())


@api_bp.route("/detect", methods=["POST"])
def api_detect():  # type: ignore[no-untyped-def]
    """Run module detection."""
    from devops_control_plane.core.use_cases.detect import run_detect

    result = run_detect(
        config_path=_config_path(),
        save=True,
        fallback_root=_project_root(),
    )

    if result.error:
        return jsonify({"error": result.error}), 400

    return jsonify(result.to_dict())


@api_bp.route("/run", methods=["POST"])
def api_run():  # type: ignore[no-untyped-def]
    """Execute an automation capability."""
    from devops_control_plane.core.use_cases.run import run_automation

    data = request.get_json(silent=True) or {}
    capability = data.get("capability", "")
    if not capability:
        return jsonify({"error": "Missing 'capability' field"}), 400

    modules = data.get("modules")
    environment = data.get("environment") or None
    dry_run = data.get("dry_run", False)
    mock_mode = data.get("mock", current_app.config.get("MOCK_MODE", False))

    executes = not (dry_run or mock_mode)
    if executes and not _run_lock.acquire(blocking=False):
        return jsonify({"error": "Another command is still running. Wait for it to finish."}), 409
    try:
        result = run_automation(
            capability=capability,
            config_path=_config_path(),
            modules=modules,
            environment=environment,
            dry_run=dry_run,
            mock_mode=mock_mode,
            has_terminal=False,
        )
    finally:
        if executes:
            _run_lock.release()

    if result.error:
        return jsonify({"error": result.error}), 400

    return jsonify(result.to_dict())


@api_bp.route("/health")
def api_health():  # type: ignore[no-untyped-def]
    """System health status."""
    from devops_control_plane.core.observability.health import check_system_health

    health = check_system_health()
    return jsonify(health.to_dict())


@api_bp.route("/capabilities")
def api_capabilities():  # type: ignore[no-untyped-def]
    """Capabilities resolved per module."""
    from devops_control_plane.core.use_cases.status import get_capabilities

    result = get_capabilities(
        config_path=_config_path(),
        project_root=_project_root(),
    )

    if "error" in result:
        return jsonify(result), 404

    return jsonify(result)
