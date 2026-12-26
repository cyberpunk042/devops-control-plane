# ── Backward-compatibility shim ─────────────────────────────────────
# Real implementation lives in devops_control_plane/core/services/secrets/env_ops.py
# This file exists so old ``from devops_control_plane.core.services.secrets_env_ops import X``
# paths keep working.  New code should import from the secrets package.

from devops_control_plane.core.services.secrets.env_ops import (  # noqa: F401
    cleanup_environment,
    create_environment,
    list_environments,
    seed_environments,
)
