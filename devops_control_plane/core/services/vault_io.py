# ── Backward-compatibility shim ─────────────────────────────────────
# Real implementation lives in devops_control_plane/core/services/vault/io.py
# This file exists so old ``from devops_control_plane.core.services.vault_io import X``
# paths keep working.  New code should import from the vault package.

from devops_control_plane.core.services.vault.io import (  # noqa: F401
    _parse_env_lines,
    _parse_meta_tags,
    _secret_file_patterns,
    detect_secret_files,
    export_vault_file,
    import_vault_file,
    list_env_keys,
    list_env_sections,
)
