"""
BACKWARD COMPATIBILITY SHIM — imports have moved to ``src.core.services.git``.

This file exists only so existing ``from src.core.services.git_gh_ops import X``
statements continue to work.  New code should import from
``src.core.services.git`` or its submodules directly.
"""

from src.core.services.git.gh_api import (  # noqa: F401
    gh_actions_dispatch,
    gh_actions_runs,
    gh_actions_workflows,
    gh_pulls,
    gh_repo_info,
    gh_status,
    gh_user,
)
from src.core.services.git.gh_auth import (  # noqa: F401
    gh_auth_device_poll,
    gh_auth_device_start,
    gh_auth_login,
    gh_auth_logout,
    gh_auth_token,
)
from src.core.services.git.gh_repo import (  # noqa: F401
    gh_repo_create,
    gh_repo_set_default_branch,
    gh_repo_set_visibility,
    git_remote_add,
    git_remote_remove,
    git_remote_rename,
    git_remote_set_url,
    git_remotes,
)
