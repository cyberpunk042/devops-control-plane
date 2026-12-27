"""
Backup & Restore operations — backward-compat re-export hub.

Shared helpers live in ``backup_common``.
Feature code lives in ``backup_archive``, ``backup_restore``,
and ``backup_extras``.
"""

from __future__ import annotations

# ── Folder scanning + archive CRUD ──
from .archive import (  # noqa: F401
    create_backup,
    delete_backup,
    folder_tree,
    list_backups,
    list_folders,
    preview_backup,
    rename_backup,
    sanitize_backup_name,
    upload_backup,
)

# ── Common helpers & constants ──
from .common import (  # noqa: F401
    DOC_EXT,
    MEDIA_EXT,
    SKIP_DIRS,
    backup_dir_for,
    classify_file,
    decrypt_archive,
    encrypt_archive,
    get_enc_key,
    read_manifest,
    resolve_folder,
    safe_backup_name,
)

# ── Git tracking + file tree + release ops ──
from .extras import (  # noqa: F401
    _cleanup_release_sidecar,
    delete_backup_release,
    file_tree_scan,
    mark_special,
    upload_backup_to_release,
)

# ── Restore / import / wipe / in-place encrypt ──
from .restore import (  # noqa: F401
    decrypt_backup_inplace,
    encrypt_backup_inplace,
    import_backup,
    plan_restore,
    restore_backup,
    wipe_folder,
)
