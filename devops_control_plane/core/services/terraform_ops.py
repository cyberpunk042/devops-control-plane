"""Terraform operations — backward-compat re-export hub.

All implementation has moved to ``devops_control_plane.core.services.terraform/``.
This file re-exports everything so existing ``from devops_control_plane.core.services.terraform_ops import X``
continues to work.
"""

from devops_control_plane.core.services.terraform import *  # noqa: F403
