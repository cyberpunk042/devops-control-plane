"""
Git domain — Git operations, authentication, and GitHub CLI integration.

Public API re-exports for backward compatibility.
Import from here or from individual submodules.
"""

# ── Git core operations ──────────────────────────────────────────────
# ── Git authentication (SSH / HTTPS) ────────────────────────────────
from devops_control_plane.core.services.git.auth import (  # noqa: F401
    add_https_credentials,
    add_ssh_key,
    check_auth,
    detect_remote_type,
    find_ssh_key,
    get_remote_url,
    git_env,
    is_auth_ok,
    is_auth_tested,
    key_has_passphrase,
)

# ── GitHub API queries ───────────────────────────────────────────────
from devops_control_plane.core.services.git.gh_api import (  # noqa: F401
    gh_actions_dispatch,
    gh_actions_runs,
    gh_actions_workflows,
    gh_pulls,
    gh_repo_info,
    gh_status,
    gh_user,
)

# ── GitHub authentication ────────────────────────────────────────────
from devops_control_plane.core.services.git.gh_auth import (  # noqa: F401
    detect_platform_capabilities,
    gh_auth_device_poll,
    gh_auth_device_poll_http,
    gh_auth_device_start,
    gh_auth_device_start_http,
    gh_auth_login,
    gh_auth_logout,
    gh_auth_token,
)

# ── GitHub repo & remote management ──────────────────────────────────
from devops_control_plane.core.services.git.gh_repo import (  # noqa: F401
    gh_repo_create,
    gh_repo_set_default_branch,
    gh_repo_set_visibility,
    git_remote_add,
    git_remote_remove,
    git_remote_rename,
    git_remote_set_url,
    git_remotes,
)
from devops_control_plane.core.services.git.ops import (  # noqa: F401
    git_commit,
    git_log,
    git_pull,
    git_push,
    git_status,
    repo_slug,
    run_gh,
    run_git,
)
