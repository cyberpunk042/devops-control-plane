"""
Kubernetes operations — backward-compat re-export hub.

All implementation has moved to ``devops_control_plane.core.services.k8s/``.
This file re-exports everything so existing ``from devops_control_plane.core.services.k8s_ops import X``
continues to work.
"""

from devops_control_plane.core.services.k8s import *  # noqa: F403
