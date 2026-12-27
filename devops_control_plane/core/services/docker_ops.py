"""
Docker & Compose operations — backward-compat re-export hub.

All implementation has moved to ``devops_control_plane.core.services.docker/``.
This file re-exports everything so existing ``from devops_control_plane.core.services.docker_ops import X``
continues to work.
"""

from devops_control_plane.core.services.docker import *  # noqa: F403
