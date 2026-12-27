"""
BACKWARD COMPATIBILITY SHIM — imports have moved to ``devops_control_plane.core.services.git``.

This file exists only so existing ``from devops_control_plane.core.services.git_ops import X``
statements continue to work.  New code should import from
``devops_control_plane.core.services.git`` or its submodules directly.
"""

from devops_control_plane.core.services.git.gh_api import (  # noqa: F401
    gh_actions_dispatch,
    gh_actions_runs,
    gh_actions_workflows,
    gh_pulls,
    gh_repo_info,
    gh_status,
    gh_user,
)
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
from devops_control_plane.core.services.git.gh_repo import (  # noqa: F401
    gh_repo_create,
    gh_repo_rename,
    gh_repo_set_default_branch,
    gh_repo_set_visibility,
    git_remote_add,
    git_remote_remove,
    git_remote_rename,
    git_remote_set_url,
    git_remotes,
)
from devops_control_plane.core.services.git.history import (  # noqa: F401
    git_filter_repo,
    git_gc,
    git_history_reset,
    git_repack,
)
from devops_control_plane.core.services.git.ops import (  # noqa: F401
    git_checkout_file,
    git_commit,
    git_diff,
    git_diff_file,
    git_log,
    git_merge_abort,
    git_merge_status,
    git_pull,
    git_push,
    git_stash,
    git_stash_list,
    git_stash_pop,
    git_status,
    repo_slug,
    run_gh,
    run_git,
)
