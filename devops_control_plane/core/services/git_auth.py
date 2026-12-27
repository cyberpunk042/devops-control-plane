"""
BACKWARD COMPATIBILITY SHIM — imports have moved to ``devops_control_plane.core.services.git.auth``.

This file exists only so existing ``from devops_control_plane.core.services.git_auth import X``
statements continue to work.  New code should import from
``devops_control_plane.core.services.git.auth`` directly.
"""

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
