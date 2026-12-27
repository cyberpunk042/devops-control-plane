# ── Backward-compatibility shim ─────────────────────────────────────
# Real implementation lives in devops_control_plane/core/services/secrets/gh_ops.py
# This file exists so old ``from devops_control_plane.core.services.secrets_gh_ops import X``
# paths keep working.  New code should import from the secrets package.

from devops_control_plane.core.services.secrets.gh_ops import (  # noqa: F401
    list_gh_secrets,
    push_secrets,
    remove_secret,
    set_secret,
)
