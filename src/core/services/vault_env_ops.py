# ── Backward-compatibility shim ─────────────────────────────────────
# Real implementation lives in src/core/services/vault/env_ops.py
# This file exists so old ``from src.core.services.vault_env_ops import X``
# paths keep working.  New code should import from the vault package.

from src.core.services.vault.env_ops import (  # noqa: F401
    # Constants & helpers
    ENV_TEMPLATE_SECTIONS,
    _ensure_templates,
    _find_section_end,
    _write_env,
    activate_env,
    # Re-exports from env_crud (via env_ops)
    add_keys,
    classify_key,
    # Create
    create_env,
    delete_key,
    get_raw_value,
    # Templates
    get_templates,
    # Key listing
    list_keys_enriched,
    move_key,
    # Environment activation
    read_active_env,
    read_env_values,
    rename_section,
    set_meta,
    toggle_local_only,
    update_key,
)
