"""
Secrets domain — public API.

Re-exports every public symbol from the secrets submodules so consumers
can import from ``devops_control_plane.core.services.secrets`` directly.
"""

# ── ops.py — helpers, gh status, key generators ────────────────────
# ── env_ops.py — GitHub environment management ─────────────────────
from devops_control_plane.core.services.secrets.env_ops import (  # noqa: F401
    cleanup_environment,
    create_environment,
    list_environments,
    seed_environments,
)

# ── gh_ops.py — GitHub secrets/variables CRUD ──────────────────────
from devops_control_plane.core.services.secrets.gh_ops import (  # noqa: F401
    list_gh_secrets,
    push_secrets,
    remove_secret,
    set_secret,
)
from devops_control_plane.core.services.secrets.ops import (  # noqa: F401
    # Shared helpers
    classify_key,
    env_path_for,
    fresh_env,
    # Key generators
    generate_key,
    gh_auto_detect,
    gh_repo_flag,
    # gh CLI status
    gh_status,
    read_env_values,
)
