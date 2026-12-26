"""
Admin API — Content preview endpoints.

Split from routes_content.py. Handles text/image/video/audio preview for both
plain and encrypted files, and saving encrypted file edits.

Blueprint: content_bp (imported from routes_content)
Prefix: /api
Routes:
    /api/content/preview            — preview a file's content
    /api/content/preview-encrypted  — decrypt + preview in memory
    /api/content/save-encrypted     — re-encrypt edited content
"""

from __future__ import annotations

import logging
from pathlib import Path

from flask import jsonify, request

from devops_control_plane.core.services.content.crypto import (
    CODE_EXTS,
    CONFIG_EXTS,
    DATA_EXTS,
    DOC_EXTS,
    SCRIPT_EXTS,
    _guess_mime,
    decrypt_file_to_memory,
)
from devops_control_plane.core.services.events.tracked import tracked

from . import content_bp
from .helpers import (
    get_enc_key as _get_enc_key,
    project_root as _project_root,
    resolve_safe_path as _resolve_safe_path,
)

logger = logging.getLogger(__name__)


# ── File preview ────────────────────────────────────────────────────

_TEXT_EXTS = (
    DOC_EXTS | CODE_EXTS | SCRIPT_EXTS | CONFIG_EXTS | DATA_EXTS
    | {".log", ".gitignore", ".dockerignore", ".editorconfig",
       "Makefile", "Dockerfile", "Procfile", "Vagrantfile"}
)

_MAX_PREVIEW_BYTES = 512 * 1024  # 512 KB


@content_bp.route("/content/preview")
def content_preview():  # type: ignore[no-untyped-def]
    """Preview a file's text content.

    Query params:
        path: relative path to the file

    Returns text content for previewable files, or an error for binary.
    """
    rel_path = request.args.get("path", "").strip()
    if not rel_path:
        return jsonify({"error": "Missing 'path'"}), 400

    target = _resolve_safe_path(rel_path)
    if target is None or not target.is_file():
        return jsonify({"error": "File not found"}), 404

    suffix = target.suffix.lower()
    mime = _guess_mime(target.name)

    # Check if text-previewable (suffix OR bare filename for extensionless files)
    is_text = suffix in _TEXT_EXTS or target.name in _TEXT_EXTS or mime.startswith("text/")

    # Check release sidecar (delegated to core)
    from devops_control_plane.core.services.content.file_ops import check_release_sidecar
    rs = check_release_sidecar(target, _project_root())

    # Common release fields for all response shapes
    rel_fields = {
        "has_release": rs["has_release"],
        "release_status": rs["release_status"],
        "release_orphaned": rs["release_orphaned"],
    }

    if not is_text:
        if mime.startswith("image/"):
            return jsonify({"type": "image", "mime": mime,
                "url": f"/api/content/download?path={rel_path}", **rel_fields})
        if mime.startswith("video/"):
            return jsonify({"type": "video", "mime": mime,
                "url": f"/api/content/download?path={rel_path}",
                "size": target.stat().st_size, **rel_fields})
        if mime.startswith("audio/"):
            return jsonify({"type": "audio", "mime": mime,
                "url": f"/api/content/download?path={rel_path}",
                "size": target.stat().st_size, **rel_fields})
        return jsonify({"type": "binary", "mime": mime,
            "error": "Cannot preview binary files", **rel_fields})

    # Read text content (limited)
    size = target.stat().st_size
    if size > _MAX_PREVIEW_BYTES:
        content = target.read_text(encoding="utf-8", errors="replace")[:_MAX_PREVIEW_BYTES]
        truncated = True
    else:
        content = target.read_text(encoding="utf-8", errors="replace")
        truncated = False

    # Build preview_content for markdown files with audit directives
    preview_content = None
    if suffix == ".md":
        try:
            from devops_control_plane.core.services.pages_builders.audit_directive import (
                auto_inject_directive,
                resolve_audit_directives,
            )
            # Auto-inject :::audit-data into a COPY for preview rendering.
            # The original `content` stays clean for the edit view.
            preview_src = auto_inject_directive(content, rel_path, _project_root())

            # Build resolved preview: replace :::audit-data with HTML
            if ":::audit-data" in preview_src:
                preview_content = resolve_audit_directives(
                    preview_src, rel_path, _project_root(),
                )
        except Exception as exc:
            logger.warning("Audit directive processing failed for %s: %s", rel_path, exc)

    resp = {
        "type": "markdown" if suffix == ".md" else "text",
        "mime": mime or "text/plain",
        "content": content,
        "truncated": truncated,
        "size": size,
        "line_count": content.count("\n") + 1,
        **rel_fields,
    }
    if preview_content is not None:
        resp["preview_content"] = preview_content

    return jsonify(resp)


# ── Preview encrypted file (in-memory decrypt) ────────────────────


@content_bp.route("/content/preview-encrypted", methods=["POST"])
def content_preview_encrypted():  # type: ignore[no-untyped-def]
    """Decrypt a .enc file in memory and return its content for preview.

    JSON body:
        path: relative path to the .enc file
        key: (optional) override key — if not provided, uses CONTENT_VAULT_ENC_KEY

    No file is written to disk.
    """
    data = request.get_json(silent=True) or {}
    rel_path = data.get("path", "").strip()
    override_key = data.get("key", "").strip()

    if not rel_path:
        return jsonify({"error": "Missing 'path'"}), 400

    target = _resolve_safe_path(rel_path)
    if target is None or not target.is_file():
        return jsonify({"error": "File not found"}), 404

    # Determine which key to use
    passphrase = override_key or _get_enc_key()
    if not passphrase:
        return jsonify({"error": "No encryption key available", "needs_key": True}), 400

    try:
        plaintext, meta = decrypt_file_to_memory(target, passphrase)
    except ValueError as e:
        error_msg = str(e)
        is_wrong_key = "Wrong key" in error_msg or "decryption failed" in error_msg
        return jsonify({
            "error": error_msg,
            "wrong_key": is_wrong_key,
        }), 400

    original_name = meta["filename"]
    mime = meta["mime_type"]
    size = len(plaintext)

    # Determine type from original filename
    suffix = Path(original_name).suffix.lower()

    # Image — return as base64 data URL
    if suffix in {".jpg", ".jpeg", ".png", ".gif", ".webp", ".svg", ".bmp", ".ico"}:
        import base64
        b64 = base64.b64encode(plaintext).decode("ascii")
        data_url = f"data:{mime};base64,{b64}"
        return jsonify({
            "type": "image",
            "url": data_url,
            "original_name": original_name,
            "mime": mime,
            "size": size,
        })

    # Video — return as base64 data URL for inline playback
    if suffix in {".mp4", ".webm", ".mov", ".avi", ".mkv"}:
        import base64
        b64 = base64.b64encode(plaintext).decode("ascii")
        data_url = f"data:{mime};base64,{b64}"
        return jsonify({
            "type": "video",
            "url": data_url,
            "original_name": original_name,
            "mime": mime,
            "size": size,
        })

    # Audio — return as base64 data URL for inline playback
    if suffix in {".mp3", ".wav", ".ogg", ".flac", ".aac", ".m4a", ".wma"}:
        import base64
        b64 = base64.b64encode(plaintext).decode("ascii")
        data_url = f"data:{mime};base64,{b64}"
        return jsonify({
            "type": "audio",
            "url": data_url,
            "original_name": original_name,
            "mime": mime,
            "size": size,
        })

    # Text / markdown
    text_suffixes = {
        ".md", ".txt", ".rst", ".csv", ".json", ".yaml", ".yml",
        ".toml", ".ini", ".cfg", ".conf", ".sh", ".bash", ".py",
        ".js", ".ts", ".html", ".css", ".xml", ".sql", ".log",
        ".env", ".gitignore", ".dockerfile",
    }

    if suffix in text_suffixes or mime.startswith("text/"):
        max_preview = 512 * 1024
        text = plaintext[:max_preview].decode("utf-8", errors="replace")
        truncated = size > max_preview

        return jsonify({
            "type": "markdown" if suffix == ".md" else "text",
            "original_name": original_name,
            "mime": mime,
            "content": text,
            "truncated": truncated,
            "size": size,
            "line_count": text.count("\n") + 1,
        })

    # Binary — no preview content
    return jsonify({
        "type": "binary",
        "original_name": original_name,
        "mime": mime,
        "size": size,
    })


# ── Save encrypted file (re-encrypt edited content) ──────────────


@content_bp.route("/content/save-encrypted", methods=["POST"])
@tracked("content.saved.encrypted")
def content_save_encrypted():  # type: ignore[no-untyped-def]
    """Save edited content back to an encrypted file."""
    from devops_control_plane.core.services.content.file_ops import save_encrypted_content

    data = request.get_json(silent=True) or {}
    rel_path = data.get("path", "").strip()
    content = data.get("content", "")
    override_key = data.get("key", "").strip() if data.get("key") else ""

    if not rel_path:
        return jsonify({"error": "Missing 'path'"}), 400

    target = _resolve_safe_path(rel_path)
    if target is None or not target.is_file():
        return jsonify({"error": "File not found"}), 404

    passphrase = override_key or _get_enc_key()
    if not passphrase:
        return jsonify({"error": "No encryption key available"}), 400

    try:
        result = save_encrypted_content(target, content, passphrase, rel_path)
        return jsonify(result)
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    except Exception as e:
        logger.exception("Failed to save encrypted %s", rel_path)
        return jsonify({"error": f"Save failed: {e}"}), 500
