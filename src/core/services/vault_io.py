# ── Backward-compatibility shim ─────────────────────────────────────
# Real implementation lives in src/core/services/vault/io.py
# This file exists so old ``from src.core.services.vault_io import X``
# paths keep working.  New code should import from the vault package.

from src.core.services.vault.io import (  # noqa: F401
    _parse_env_lines,
    _parse_meta_tags,
    _secret_file_patterns,
    detect_secret_files,
    export_vault_file,
    import_vault_file,
    list_env_keys,
    list_env_sections,
)
