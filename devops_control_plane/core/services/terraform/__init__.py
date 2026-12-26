"""
Terraform — detection, validation, planning, actions, generation.

Sub-modules::

    ops.py       — detect, validate, plan, state, workspaces
    actions.py   — init, apply, destroy, output, workspace select, fmt
    generate.py  — HCL generation (main.tf, variables.tf, outputs.tf)

Public re-exports below keep ``from devops_control_plane.core.services.terraform import X`` working.
"""

from __future__ import annotations

# ── Actions (mutating) ──
from .actions import (  # noqa: F401
    terraform_apply,
    terraform_destroy,
    terraform_fmt,
    terraform_init,
    terraform_output,
    terraform_workspace_select,
)

# ── Generate ──
from .generate import (  # noqa: F401
    generate_terraform,
    generate_terraform_k8s,
    terraform_to_docker_registry,
)

# ── Ops (detect + read-only) ──
from .ops import (  # noqa: F401
    terraform_plan,
    terraform_state,
    terraform_status,
    terraform_validate,
    terraform_workspaces,
)
