"""
Content — encryption, file ops, listing, optimization, release management.

Sub-modules::

    crypto.py           — COVAULT envelope encryption/decryption, file classification
    crypto_ops.py       — high-level encrypt/decrypt with audit integration
    file_ops.py         — CRUD operations on content files (upload, delete, rename, move)
    file_advanced.py    — advanced file ops (restore from release, sidecar checks)
    listing.py          — folder detection, file listing, size formatting
    optimize.py         — image/text optimization, storage classification
    optimize_video.py   — video/audio optimization with ffmpeg
    release.py          — GitHub release upload/cleanup, sidecar management
    release_sync.py     — restore large files from releases, release inventory

Public re-exports below keep ``from devops_control_plane.core.services.content import X`` working.
"""

from __future__ import annotations

# ── Crypto ──
from .crypto import (  # noqa: F401
    _EXT_MIME,
    DEFAULT_CONTENT_DIRS,
    _guess_mime,
    classify_file,
    decrypt_content_file,
    decrypt_file,
    decrypt_file_to_memory,
    detect_content_folders,
    encrypt_content_file,
    encrypt_file,
    format_size,
    is_covault_file,
    list_folder_contents,
    list_folder_contents_recursive,
    read_metadata,
)

# ── File Ops ──
from .file_ops import (  # noqa: F401
    check_release_sidecar,
    create_content_folder,
    delete_content_file,
    list_all_project_folders,
    move_content_file,
    rename_content_file,
    resolve_safe_path,
    save_content_file,
    save_encrypted_content,
    setup_enc_key,
    upload_content_file,
)

# ── Listing ──
# (already re-exported through crypto.py)
# ── Optimize ──
from .optimize import (  # noqa: F401
    cancel_active_optimization,
    classify_storage,
    get_optimization_status,
    optimize_image,
    optimize_media,
    optimize_text,
    should_optimize_image,
)

# ── Release ──
from .release import (  # noqa: F401
    cancel_release_upload,
    cleanup_release_sidecar,
    delete_release_asset,
    get_all_release_statuses,
    get_release_status,
    list_release_assets,
    release_inventory,
    remove_orphaned_sidecar,
    restore_large_files,
    upload_to_release_bg,
)
