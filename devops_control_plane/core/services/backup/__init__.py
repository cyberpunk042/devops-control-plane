"""
Backup & Restore — archive creation, restore, release integration.

Sub-modules::

    common.py    — shared helpers (classify, enc key, archive encrypt/decrypt)
    archive.py   — folder scanning, archive CRUD, upload
    restore.py   — restore, import, wipe, in-place encrypt/decrypt
    extras.py    — git tracking, file tree, release upload/delete

Public re-exports below keep ``from devops_control_plane.core.services.backup import X`` working.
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
    restore_backup,
    wipe_folder,
)
