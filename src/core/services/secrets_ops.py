# ── Backward-compatibility shim ─────────────────────────────────────
# Real implementation lives in src/core/services/secrets/
# This file exists so old ``from src.core.services.secrets_ops import X``
# and ``from src.core.services import secrets_ops`` paths keep working.
# New code should import from the secrets package.

# Re-exports from sub-modules (was at bottom of original secrets_ops.py)
from src.core.services.secrets.env_ops import (  # noqa: F401
    cleanup_environment,
    create_environment,
    list_environments,
    seed_environments,
)
from src.core.services.secrets.gh_ops import (  # noqa: F401
    list_gh_secrets,
    push_secrets,
    remove_secret,
    set_secret,
)
from src.core.services.secrets.ops import (  # noqa: F401
    classify_key,
    env_path_for,
    fresh_env,
    generate_key,
    gh_auto_detect,
    gh_repo_flag,
    gh_status,
    read_env_values,
)
