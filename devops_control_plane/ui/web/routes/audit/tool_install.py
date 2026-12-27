"""
Tool install endpoints — install, resolve, check, version, status.

Routes registered on ``audit_bp`` from the parent package.

Endpoints:
    POST /audit/install-tool       — install a missing devops tool
    POST /audit/remediate          — remediation SSE stream
    POST /audit/check-deps         — check system packages
    POST /audit/resolve-choices    — get choices before install
    POST /audit/install-plan       — generate an ordered install plan
    POST /audit/update-plan        — generate an update plan (posture remediation)
    POST /audit/update-plan/batch  — generate a batch update plan
    GET  /tools/status             — centralized tool availability
    POST /audit/update-tool        — update installed tool (synchronous)
    POST /audit/check-updates      — check tools for version info
    POST /audit/tool-version       — get version of a single tool
    POST /audit/remove-tool        — remove an installed tool
"""

from __future__ import annotations

from flask import current_app, jsonify, request

from devops_control_plane.core.services.events.tracked import tracked
from devops_control_plane.core.services.tool_install.path_refresh import (
    refresh_server_path as _refresh_server_path,
)
from devops_control_plane.ui.web.helpers import bust_tool_caches

from . import audit_bp


@audit_bp.route("/audit/install-tool", methods=["POST"])
@tracked("tools.installed")
def audit_install_tool():
    """Install a missing devops tool."""
    from devops_control_plane.core.services.tool_install import install_tool

    body = request.get_json(silent=True) or {}
    result = install_tool(
        tool=body.get("tool", ""),
        cli=body.get("cli", ""),
        sudo_password=body.get("sudo_password", ""),
        override_command=body.get("override_command"),
    )

    # On successful install, bust server-side caches so status re-detects
    if result.get("ok") or result.get("already_installed"):
        bust_tool_caches()
        current_app.logger.info("Cache busted after installing %s", body.get("tool"))

    status = 200 if result.get("ok") or result.get("needs_sudo") or result.get("missing_dependency") or result.get("remediation") else 400
    return jsonify(result), status


@audit_bp.route("/audit/remediate", methods=["POST"])
@tracked("tools.remediated")
def audit_remediate():
    """Execute a remediation action with streaming output (SSE)."""
    import json as _json
    import subprocess as _sp

    from flask import Response, stream_with_context

    body = request.get_json(silent=True) or {}
    cmd = body.get("override_command")
    tool = body.get("tool", "")
    sudo_password = body.get("sudo_password", "")

    if not cmd:
        return jsonify({"ok": False, "error": "No command provided"}), 400

    # Wrap with sudo if password provided
    if sudo_password:
        cmd = ["sudo", "-S", *cmd] if isinstance(cmd, list) else f"sudo -S {cmd}"

    def generate():
        try:
            proc = _sp.Popen(
                cmd,
                stdin=_sp.PIPE if sudo_password else None,
                stdout=_sp.PIPE,
                stderr=_sp.STDOUT,
                text=True,
                bufsize=1,
            )
            if sudo_password:
                assert proc.stdin is not None  # stdin=PIPE with a password
                proc.stdin.write(sudo_password + "\n")
                proc.stdin.flush()
                proc.stdin.close()
            assert proc.stdout is not None  # stdout=PIPE
            for line in proc.stdout:
                yield f"data: {_json.dumps({'line': line.rstrip()})}\n\n"
            proc.wait()

            ok = proc.returncode == 0
            from devops_control_plane.core.services.events.emit import emit_event
            emit_event(
                "tools.remediation.completed" if ok else "tools.remediation.failed",
                summary=f"Remediation: {tool or 'command'} — {'done' if ok else 'exit ' + str(proc.returncode)}",
                status="ok" if ok else "error",
                detail={"tool": tool, "exit_code": proc.returncode})
            yield f"data: {_json.dumps({'done': True, 'ok': ok, 'exit_code': proc.returncode})}\n\n"

            # Bust caches on success
            if ok:
                _refresh_server_path()
                bust_tool_caches()
        except Exception as exc:
            try:
                from devops_control_plane.core.services.events.emit import emit_event
                emit_event("tools.remediation.failed",
                            summary=f"Remediation crashed: {tool or 'command'} — {str(exc)[:60]}",
                            status="error", detail={"tool": tool, "error": str(exc)[:200]})
            except Exception:
                pass
            yield f"data: {_json.dumps({'done': True, 'ok': False, 'error': str(exc)})}\n\n"

    return Response(
        stream_with_context(generate()),
        mimetype="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@audit_bp.route("/audit/check-deps", methods=["POST"])
def audit_check_deps():
    """Check if system packages are installed.

    Request body:
        {"packages": ["libssl-dev", "pkg-config"]}
        or with explicit pm:
        {"packages": ["openssl-devel"], "pkg_manager": "dnf"}

    If pkg_manager is not provided, auto-detects from system profile.
    """
    from devops_control_plane.core.services.tool_install import check_system_deps

    body = request.get_json(silent=True) or {}
    packages = body.get("packages", [])
    if not packages:
        return jsonify({"missing": [], "installed": []}), 200

    pkg_manager = body.get("pkg_manager")
    if not pkg_manager:
        from devops_control_plane.core.services.dev_overrides import resolve_system_profile
        os_info, _ = resolve_system_profile(current_app.config["PROJECT_ROOT"])
        pkg_manager = os_info.get("package_manager", {}).get("primary", "apt")

    result = check_system_deps(packages, pkg_manager)
    return jsonify(result), 200


@audit_bp.route("/audit/resolve-choices", methods=["POST"])
def audit_resolve_choices():
    """Pass 1 — Get choices the user must make before installing a tool.

    Request body:
        {"tool": "docker"}

    Response:
        Decision tree with choices, inputs, defaults, disabled options.
        If the tool has no choices, returns ``auto_resolve: true``.
    """
    from devops_control_plane.core.services.dev_overrides import resolve_system_profile
    from devops_control_plane.core.services.tool_install import resolve_choices

    body = request.get_json(silent=True) or {}
    tool = body.get("tool", "").strip().lower()
    if not tool:
        return jsonify({"error": "No tool specified"}), 400

    system_profile, _ = resolve_system_profile(current_app.config["PROJECT_ROOT"])
    result = resolve_choices(tool, system_profile)

    status = 200 if not result.get("error") else 422
    return jsonify(result), status


@audit_bp.route("/audit/install-plan", methods=["POST"])
def audit_install_plan():
    """Generate an ordered install plan for a tool.

    Request body:
        {"tool": "cargo-outdated"}
        — or with choice answers (Phase 4 two-pass) —
        {"tool": "docker", "answers": {"variant": "docker-ce"}}

    Response:
        Plan dict with steps, or error if tool can't be installed.
    """
    from devops_control_plane.core.services.dev_overrides import resolve_system_profile
    from devops_control_plane.core.services.tool_install import (
        resolve_install_plan,
        resolve_install_plan_with_choices,
    )

    body = request.get_json(silent=True) or {}
    tool = body.get("tool", "").strip().lower()
    if not tool:
        return jsonify({"error": "No tool specified"}), 400

    answers = body.get("answers", {})
    system_profile, _ = resolve_system_profile(current_app.config["PROJECT_ROOT"])

    if answers:
        plan = resolve_install_plan_with_choices(tool, system_profile, answers)
    else:
        plan = resolve_install_plan(tool, system_profile)

    status = 200 if not plan.get("error") else 422
    return jsonify(plan), status


# ── Update plan routes ───────────────────────────────────────


@audit_bp.route("/audit/update-plan", methods=["POST"])
def audit_update_plan():
    """Resolve an update plan for an installed but outdated tool.

    Produces a plan in the same format as ``/audit/install-plan``
    so the frontend ``showStepModal()`` can reuse the existing UI.

    Request body:
        {"tool": "docker", "prefer_method": "_default"}

    The optional ``prefer_method`` forces a specific update method
    (e.g. ``_default`` for direct download when apt can't upgrade).

    Response:
        {"tool": "docker", "label": "Docker", "action": "update",
         "from_version": "24.0.7", "steps": [...], ...}
    """
    from devops_control_plane.core.services.dev_overrides import resolve_system_profile
    from devops_control_plane.core.services.tool_install.resolver.update_resolution import (
        resolve_update_plan,
    )

    body = request.get_json(silent=True) or {}
    tool = body.get("tool", "").strip().lower()
    prefer_method = body.get("prefer_method", "")

    if not tool:
        return jsonify({"error": "No tool specified"}), 400

    _refresh_server_path()
    system_profile, _ = resolve_system_profile(current_app.config["PROJECT_ROOT"])
    plan = resolve_update_plan(tool, system_profile, prefer_method=prefer_method or None)

    status = 200 if not plan.get("error") else 400
    return jsonify(plan), status


@audit_bp.route("/audit/update-plan/batch", methods=["POST"])
def audit_update_plan_batch():
    """Resolve a combined update plan for multiple outdated tools.

    Merges individual update plans into a single multi-tool plan
    that the step modal can execute sequentially.

    Request body:
        {"tools": ["docker", "kubectl", "helm"]}

    Response:
        {"tools": [...], "action": "batch_update",
         "steps": [...merged...], "skipped": [...], ...}
    """
    from devops_control_plane.core.services.dev_overrides import resolve_system_profile
    from devops_control_plane.core.services.tool_install.resolver.update_resolution import (
        resolve_batch_update_plan,
    )

    body = request.get_json(silent=True) or {}
    tools = body.get("tools", [])

    if not tools or not isinstance(tools, list):
        return jsonify({"error": "No tools specified (expected list)"}), 400

    _refresh_server_path()
    system_profile, _ = resolve_system_profile(current_app.config["PROJECT_ROOT"])
    plan = resolve_batch_update_plan(tools, system_profile)

    status = 200 if not plan.get("error") else 400
    return jsonify(plan), status


@audit_bp.route("/tools/status")
def tools_status():
    """Centralized tool availability status.

    Returns all registered tools with availability, category,
    install type, and whether an install recipe exists.
    """
    force = request.args.get("bust", "") == "1"

    from devops_control_plane.core.services.mediator import get_mediator
    m = get_mediator()
    result = m.get("catalog.tools", force=force)
    return jsonify(result["data"])


# ── Update & version routes ─────────────────────────────────


@audit_bp.route("/audit/update-tool", methods=["POST"])
@tracked("tools.updated")
def audit_update_tool():
    """Update an installed tool to its latest version.

    Request body:
        {"tool": "ruff", "sudo_password": "..."}

    Response:
        {"ok": true, "from_version": "...", "to_version": "..."}
    """
    from devops_control_plane.core.services.tool_install import update_tool

    body = request.get_json(silent=True) or {}
    tool = body.get("tool", "").strip().lower()
    if not tool:
        return jsonify({"error": "No tool specified"}), 400

    result = update_tool(
        tool,
        sudo_password=body.get("sudo_password", ""),
    )

    # On success, bust server-side caches
    if result.get("ok"):
        bust_tool_caches()
        current_app.logger.info("Cache busted after updating %s", tool)

    status = 200 if result.get("ok") else 400
    return jsonify(result), status


@audit_bp.route("/audit/check-updates", methods=["POST"])
def audit_check_updates():
    """Check installed tools for version info.

    Request body (optional):
        {"tools": ["ruff", "docker"]}

    Response:
        {"updates": [{"tool": "ruff", "installed": true, "version": "0.5.1", ...}]}
    """
    from devops_control_plane.core.services.tool_install import check_updates

    body = request.get_json(silent=True) or {}
    tools = body.get("tools")  # None = check all

    return jsonify({"updates": check_updates(tools)})


@audit_bp.route("/audit/tool-version", methods=["POST"])
def audit_tool_version():
    """Get version of a single installed tool.

    Request body:
        {"tool": "ruff"}

    Response:
        {"tool": "ruff", "version": "0.5.1"}
    """
    from devops_control_plane.core.services.tool_install import get_tool_version

    body = request.get_json(silent=True) or {}
    tool = body.get("tool", "").strip().lower()
    if not tool:
        return jsonify({"error": "No tool specified"}), 400

    version = get_tool_version(tool)
    return jsonify({"tool": tool, "version": version})


# ── Tool Removal ───────────────────────────────────────────────

@audit_bp.route("/audit/remove-tool", methods=["POST"])
@tracked("tools.removed")
def audit_remove_tool():
    """Remove an installed tool.

    Request body:
        {"tool": "cargo-audit", "sudo_password": "..."}

    Response:
        {"ok": true, "message": "cargo-audit removed"}
    """
    from devops_control_plane.core.services.tool_install import remove_tool

    body = request.get_json(silent=True) or {}
    tool = body.get("tool", "").strip().lower()
    sudo_password = body.get("sudo_password", "")

    if not tool:
        return jsonify({"error": "No tool specified"}), 400

    result = remove_tool(tool, sudo_password=sudo_password)
    if result.get("ok"):
        # Bust caches after removal
        _refresh_server_path()
        bust_tool_caches()
        return jsonify({
            "ok": True,
            "message": f"{tool} removed",
        })
    else:
        return jsonify({
            "ok": False,
            "error": result.get("error", f"Failed to remove {tool}"),
        }), 500
