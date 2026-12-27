"""
Vault domain — public API.

Re-exports every public symbol from the vault submodules so consumers
can import from ``devops_control_plane.core.services.vault`` directly.
"""

# ── core.py — crypto, lock/unlock, session, auto-lock ──────────────
from devops_control_plane.core.services.vault.core import (  # noqa: F401
    EXPORT_FORMAT,
    EXPORT_KDF_ITERATIONS,
    IV_BYTES,
    # Constants
    KDF_ITERATIONS,
    KEY_BYTES,
    SALT_BYTES,
    TAG_BYTES,
    VAULT_SUFFIX,
    _derive_key,
    # Internal — used by io.py and env_ops.py
    _vault_path_for,
    auto_lock,
    # Session state
    get_passphrase,
    get_project_root,
    has_any_passphrase,
    lock_vault,
    register_passphrase,
    set_auto_lock_minutes,
    # Project root delegates
    set_project_root,
    touch_activity,
    unlock_vault,
    # Core operations
    vault_status,
)

# ── env_ops.py — .env file operations ──────────────────────────────
from devops_control_plane.core.services.vault.env_ops import (  # noqa: F401
    ENV_TEMPLATE_SECTIONS,
    activate_env,
    # Re-exported from env_crud via env_ops
    add_keys,
    classify_key,
    create_env,
    delete_key,
    get_raw_value,
    get_templates,
    list_keys_enriched,
    move_key,
    read_active_env,
    read_env_values,
    rename_section,
    set_meta,
    toggle_local_only,
    update_key,
)

# ── io.py — export/import, detection, .env parsing ─────────────────
from devops_control_plane.core.services.vault.io import (  # noqa: F401
    _parse_env_lines,
    detect_secret_files,
    export_vault_file,
    import_vault_file,
    list_env_keys,
    list_env_sections,
)
