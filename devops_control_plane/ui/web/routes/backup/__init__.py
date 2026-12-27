"""
Admin API — Backup & Restore core module.

Blueprint: backup_bp
Prefix: /api

This module defines the blueprint and hosts the folder-tree endpoints.

Route handlers are split across sub-modules for maintainability:

    routes_backup.py          — (this file) blueprint, helpers, folder-tree, folders
    routes_backup_ops.py      — upload-release, encrypt, decrypt, delete-release, rename, mark-special
    routes_backup_tree.py     — expandable file tree filtered by type
    routes_backup_archive.py  — export, list, preview, download, upload
    routes_backup_restore.py  — restore, import, wipe, delete

Routes (this file):
    /api/backup/folders      — list all scannable project folders
    /api/backup/folder-tree  — recursive directory tree for selection
"""

from __future__ import annotations

import logging

from flask import (
    Blueprint,
    jsonify,
    request,
)

from devops_control_plane.core.services.backup import ops as backup_ops
from devops_control_plane.ui.web.helpers import project_root as _project_root

backup_bp = Blueprint("backup", __name__)
logger = logging.getLogger(__name__)




# ── Folder tree endpoint ───────────────────────────────────────────


@backup_bp.route("/backup/folder-tree")
def api_folder_tree():  # type: ignore[no-untyped-def]
    """Return the full recursive directory tree for folder selection."""
    max_depth = min(int(request.args.get("depth", "6")), 10)
    folders = backup_ops.folder_tree(_project_root(), max_depth=max_depth)
    return jsonify({"tree": folders})


@backup_bp.route("/backup/folders")
def api_folders():  # type: ignore[no-untyped-def]
    """Flat list of all top-level scannable folders."""
    folders = backup_ops.list_folders(_project_root())
    return jsonify({"folders": folders})


# ── Import sub-modules to register their routes on backup_bp ──────
# These imports MUST come after backup_bp is defined (circular import guard).

from . import (  # noqa: E402 — needs the blueprint above
    archive,  # noqa: F401 — registers routes
    ops,  # noqa: F401 — registers routes
    restore,  # noqa: F401 — registers routes
    tree,  # noqa: F401 — registers routes
)
