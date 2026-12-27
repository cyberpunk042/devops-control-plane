"""
Pages API routes — segment CRUD, build, deploy.

Blueprint: pages_api_bp
Prefix: /api

Endpoints:
    GET  /pages/segments         — list all segments
    POST /pages/segments         — add a new segment
    PUT  /pages/segments/<name>  — update segment config
    DEL  /pages/segments/<name>  — remove a segment
    GET  /pages/meta             — get pages metadata
    POST /pages/meta             — update pages metadata
    GET  /pages/builders         — list available builders
    GET  /pages/features         — list builder features
    GET  /pages/resolve-file     — resolve file path to segments
    POST /pages/builders/<n>/install — install a builder (SSE)
    POST /pages/build/<name>     — build a segment
    GET  /pages/build-status/<n> — build status
    POST /pages/build-all        — build all segments
    POST /pages/merge            — merge outputs
    POST /pages/deploy           — deploy to gh-pages
    POST /pages/init             — auto-init from project.yml
    POST /pages/preview/<name>   — start preview
    DEL  /pages/preview/<name>   — stop preview
    GET  /pages/previews         — list previews
    POST /pages/ci               — generate CI workflow
    POST /pages/build-stream/<n> — build with SSE streaming

Thin HTTP wrappers over ``devops_control_plane.core.services.pages_engine``.
"""

from __future__ import annotations

import json
import logging

from flask import Blueprint, Response, jsonify, request

from devops_control_plane.core.services.events.tracked import tracked
from devops_control_plane.core.services.pages.engine import (
    add_segment,
    # Build
    build_segment,
    # Build streaming
    build_segment_stream,
    deploy_to_ghpages,
    # Setup detection
    detect_pages_setup,
    # CI
    generate_ci_workflow,
    get_build_status,
    # Metadata
    get_pages_meta,
    # Segment CRUD
    get_segments as _get_segments,
    # Auto-init
    init_pages_from_project,
    install_builder_events,
    # Install streaming
    install_builder_stream,
    # Builder / feature listing
    list_feature_categories,
    list_previews,
    # Merge + Deploy
    merge_segments,
    remove_segment,
    # File resolution
    resolve_file_to_segments,
    # Pipeline scanner
    scan_project_pipelines,
    set_pages_meta,
    # Preview
    start_preview,
    stop_preview,
    update_segment,
)
from devops_control_plane.core.services.pages_builders import SegmentConfig
from devops_control_plane.ui.web.helpers import project_root as _project_root, requires_git_auth

logger = logging.getLogger(__name__)

pages_api_bp = Blueprint("pages_api", __name__)


# ── Segments CRUD ───────────────────────────────────────────────────


@pages_api_bp.route("/pages/segments")
def list_segments():  # type: ignore[no-untyped-def]
    """List all configured segments."""
    force = request.args.get("bust", "") == "1"

    from devops_control_plane.core.services.mediator import get_mediator
    m = get_mediator()
    result = m.get("catalog.pages", force=force)
    return jsonify(result["data"])


@pages_api_bp.route("/pages/segments", methods=["POST"])
@tracked("pages.segment.created")
def create_segment():  # type: ignore[no-untyped-def]
    """Add a new segment."""
    data = request.get_json(silent=True) or {}
    name = data.get("name", "").strip()
    if not name:
        return jsonify({"error": "Segment name is required"}), 400

    seg = SegmentConfig(
        name=name,
        source=data.get("source", name),
        builder=data.get("builder", "raw"),
        path=data.get("path", f"/{name}"),
        auto=data.get("auto", False),
        config=data.get("config", {}),
    )

    try:
        add_segment(_project_root(), seg)
    except ValueError as e:
        return jsonify({"error": str(e)}), 409 if "already exists" in str(e) else 400

    return jsonify({"ok": True, "segment": name})


@pages_api_bp.route("/pages/segments/<name>", methods=["PUT"])
@tracked("pages.segment.updated")
def update_segment_route(name: str):  # type: ignore[no-untyped-def]
    """Update segment config."""
    data = request.get_json(silent=True) or {}
    try:
        update_segment(_project_root(), name, data)
    except ValueError as e:
        return jsonify({"error": str(e)}), 404
    return jsonify({"ok": True})


@pages_api_bp.route("/pages/segments/<name>", methods=["DELETE"])
@tracked("pages.segment.deleted")
def delete_segment_route(name: str):  # type: ignore[no-untyped-def]
    """Remove a segment."""
    try:
        remove_segment(_project_root(), name)
    except ValueError as e:
        return jsonify({"error": str(e)}), 404
    return jsonify({"ok": True})


# ── Pages metadata ──────────────────────────────────────────────────


@pages_api_bp.route("/pages/meta")
def get_meta():  # type: ignore[no-untyped-def]
    """Get top-level pages config."""
    return jsonify(get_pages_meta(_project_root()))


@pages_api_bp.route("/pages/meta", methods=["POST"])
def set_meta():  # type: ignore[no-untyped-def]
    """Update pages metadata."""
    data = request.get_json(silent=True) or {}
    set_pages_meta(_project_root(), data)
    return jsonify({"ok": True})


# ── Builders ────────────────────────────────────────────────────────


@pages_api_bp.route("/pages/builders")
def list_builders_route():  # type: ignore[no-untyped-def]
    """List available page builders with pipeline stage info."""
    force = request.args.get("bust", "") == "1"

    from devops_control_plane.core.services.mediator import get_mediator
    m = get_mediator()
    result = m.get("catalog.builders", force=force)
    return jsonify(result["data"])


@pages_api_bp.route("/pages/resolve-file")
def resolve_file_to_pages():  # type: ignore[no-untyped-def]
    """Resolve a content vault file path to Pages preview URLs."""
    file_path = request.args.get("path", "").strip()
    return jsonify({"matches": resolve_file_to_segments(_project_root(), file_path)})


@pages_api_bp.route("/pages/features")
def list_features_route():  # type: ignore[no-untyped-def]
    """List available builder features for the configuration wizard."""
    return jsonify({"categories": list_feature_categories()})


@pages_api_bp.route("/pages/builders/<name>/install", methods=["POST"])
@tracked("pages.builder.install.started")
def install_builder_route(name: str):  # type: ignore[no-untyped-def]
    """Install a builder's dependencies (SSE stream)."""
    preflight = install_builder_stream(name)
    if preflight is not None:
        # Quick response — already installed, not found, or no install cmd
        status = 404 if "error" in preflight and "not found" in preflight["error"] else (
            400 if "error" in preflight else 200
        )
        return jsonify(preflight), status

    # Stream installation events, emit timeline event at completion
    def sse():  # type: ignore[no-untyped-def]
        from devops_control_plane.core.services.events.emit import emit_event
        last_done = None
        try:
            for event in install_builder_events(name):
                if event.get("type") == "done":
                    last_done = event
                yield f"data: {json.dumps(event)}\n\n"
        except Exception as exc:
            emit_event("pages.builder.install.failed",
                        summary=f"Builder install crashed: {name} — {str(exc)[:60]}",
                        status="error",
                        detail={"builder": name, "error": str(exc)[:200]})
            yield f"data: {json.dumps({'type': 'done', 'ok': False, 'error': str(exc)})}\n\n"
            return

        # Emit timeline event from the final done event
        if last_done is not None:
            ok = last_done.get("ok", False)
            msg = last_done.get("message", "") or last_done.get("error", "")
            emit_event(
                "pages.builder.install.completed" if ok else "pages.builder.install.failed",
                summary=f"Builder install: {name} — {msg[:60]}",
                status="ok" if ok else "error",
                detail={"builder": name, "ok": ok, "message": msg[:200]},
            )

    return Response(sse(), mimetype="text/event-stream")


# ── Build ───────────────────────────────────────────────────────────


@pages_api_bp.route("/pages/build/<name>", methods=["POST"])
@tracked("pages.segment.built")
def build_segment_route(name: str):  # type: ignore[no-untyped-def]
    """Build a single segment."""
    result = build_segment(_project_root(), name)
    resp = {
        "ok": result.ok,
        "segment": result.segment,
        "duration_ms": result.duration_ms,
        "error": result.error,
    }
    if result.ok and result.output_dir:
        resp["serve_url"] = f"/pages/site/{name}/"
    return jsonify(resp)


@pages_api_bp.route("/pages/build-status/<name>")
def build_status_route(name: str):  # type: ignore[no-untyped-def]
    """Get build status for a segment."""
    status = get_build_status(_project_root(), name)
    if status is None:
        return jsonify({"built": False})
    return jsonify({"built": True, **status})


@pages_api_bp.route("/pages/build-all", methods=["POST"])
@tracked("pages.all.built")
def build_all_route():  # type: ignore[no-untyped-def]
    """Build all segments."""
    root = _project_root()
    segments = _get_segments(root)
    results = []
    for seg in segments:
        r = build_segment(root, seg.name)
        results.append({
            "segment": seg.name,
            "ok": r.ok,
            "error": r.error,
            "duration_ms": r.duration_ms,
        })
    return jsonify({
        "ok": all(r["ok"] for r in results),
        "results": results,
    })


# ── Merge + Deploy ──────────────────────────────────────────────────


@pages_api_bp.route("/pages/merge", methods=["POST"])
@tracked("pages.merged")
def merge_route():  # type: ignore[no-untyped-def]
    """Merge all built segments into a single output."""
    return jsonify(merge_segments(_project_root()))


@pages_api_bp.route("/pages/deploy", methods=["POST"])
@requires_git_auth
@tracked("pages.deployed")
def deploy_route():  # type: ignore[no-untyped-def]
    """Deploy merged output to gh-pages."""
    return jsonify(deploy_to_ghpages(_project_root()))


# ── Init ────────────────────────────────────────────────────────────


@pages_api_bp.route("/pages/init", methods=["POST"])
@tracked("pages.initialized")
def init_pages():  # type: ignore[no-untyped-def]
    """Initialize pages config from project.yml content_folders."""
    data = request.get_json(silent=True) or {}
    flush_auto = data.get("flush_auto", False)
    keep_segments = data.get("keep_segments", None)
    return jsonify(init_pages_from_project(
        _project_root(),
        flush_auto=flush_auto,
        keep_segments=keep_segments,
    ))


@pages_api_bp.route("/pages/detect", methods=["POST"])
def detect_pages():  # type: ignore[no-untyped-def]
    """Detect pages setup state for the full setup wizard."""
    return jsonify(detect_pages_setup(_project_root()))


@pages_api_bp.route("/pages/scan-pipeline", methods=["POST"])
def scan_pipeline():  # type: ignore[no-untyped-def]
    """Scan project for existing build pipelines.

    Accepts optional ``project_path`` in POST body to scan an external
    project.  Paths are resolved relative to the control plane's
    project root, so ``../systems-course`` works.

    Returns detected build scripts, frameworks, CI workflows,
    and a suggested Pages segment configuration.
    """
    from dataclasses import asdict

    data = request.get_json(silent=True) or {}
    custom_path = data.get("project_path", "").strip()

    if custom_path:
        scan_root = (_project_root() / custom_path).resolve()
        if not scan_root.is_dir():
            return jsonify({"error": f"Path not found: {custom_path}"}), 400
    else:
        scan_root = _project_root()

    result = scan_project_pipelines(scan_root)
    return jsonify(asdict(result))


@pages_api_bp.route("/pages/patch-script", methods=["POST"])
def patch_script():  # type: ignore[no-untyped-def]
    """Apply a remediation patch to a build script.

    Expects JSON body with:
        script_path:   Relative path to the script
        line_number:   1-indexed line number to replace
        current_line:  Expected current content (safety check)
        proposed_line: Replacement content
        project_path:  Optional, resolve relative to project root
    """
    data = request.get_json(silent=True) or {}
    script_path = data.get("script_path", "").strip()
    line_number = data.get("line_number", 0)
    current_line = data.get("current_line", "")
    proposed_line = data.get("proposed_line", "")
    custom_path = data.get("project_path", "").strip()

    if not script_path or not line_number or not proposed_line:
        return jsonify({"error": "Missing required fields"}), 400

    root = _project_root()
    if custom_path:
        root = (root / custom_path).resolve()

    script_file = root / script_path
    if not script_file.is_file():
        return jsonify({"error": f"Script not found: {script_path}"}), 404

    try:
        lines = script_file.read_text(encoding="utf-8").splitlines(True)
    except Exception as e:
        return jsonify({"error": f"Cannot read script: {e}"}), 500

    idx = line_number - 1
    if idx < 0 or idx >= len(lines):
        return jsonify({
            "error": f"Line {line_number} out of range (file has {len(lines)} lines)"
        }), 400

    actual_line = lines[idx].rstrip("\n\r")
    if current_line and actual_line.rstrip() != current_line.rstrip():
        return jsonify({
            "error": "Line content mismatch — the script may have been "
                     "modified since scanning.",
            "expected": current_line.rstrip(),
            "actual": actual_line.rstrip(),
        }), 409

    # Apply the patch
    old_line = lines[idx]
    lines[idx] = proposed_line + "\n"

    try:
        script_file.write_text("".join(lines), encoding="utf-8")
    except Exception as e:
        return jsonify({"error": f"Cannot write script: {e}"}), 500

    return jsonify({
        "ok": True,
        "script_path": script_path,
        "line_number": line_number,
        "old_line": old_line.rstrip(),
        "new_line": proposed_line,
    })


# ── Preview ─────────────────────────────────────────────────────────


@pages_api_bp.route("/pages/preview/<name>", methods=["POST"])
def start_preview_route(name: str):  # type: ignore[no-untyped-def]
    """Start a preview server for a segment."""
    return jsonify(start_preview(_project_root(), name))


@pages_api_bp.route("/pages/preview/<name>", methods=["DELETE"])
def stop_preview_route(name: str):  # type: ignore[no-untyped-def]
    """Stop a preview server."""
    return jsonify(stop_preview(name))


@pages_api_bp.route("/pages/previews")
def list_previews_route():  # type: ignore[no-untyped-def]
    """List running preview servers."""
    return jsonify({"previews": list_previews()})


# ── CI Workflow Generation ──────────────────────────────────────────


@pages_api_bp.route("/pages/ci", methods=["POST"])
@tracked("pages.ci.generated")
def generate_ci_route():  # type: ignore[no-untyped-def]
    """Generate GitHub Actions workflow for Pages deployment."""
    return jsonify(generate_ci_workflow(_project_root()))


# ── SSE Build Log Streaming (Pipeline-Aware) ───────────────────────


@pages_api_bp.route("/pages/build-stream/<name>", methods=["POST"])
@tracked("pages.build.started")
def build_stream_route(name: str):  # type: ignore[no-untyped-def]
    """Build a segment with stage-aware SSE streaming."""
    root = _project_root()
    clean = request.args.get("clean", "").lower() in ("true", "1", "yes")
    wipe = request.args.get("wipe", "").lower() in ("true", "1", "yes")
    no_minify = request.args.get("no_minify", "").lower() in ("true", "1", "yes")

    def sse():  # type: ignore[no-untyped-def]
        for event in build_segment_stream(
            root, name,
            clean=clean, wipe=wipe, no_minify=no_minify,
        ):
            yield f"data: {json.dumps(event)}\n\n"

    return Response(sse(), mimetype="text/event-stream")
