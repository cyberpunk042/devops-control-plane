"""
CI/CD domain — detection, analysis, generation, and composition.

Public API re-exports for backward-compatible ``from devops_control_plane.core.services.ci import X``.
"""

from devops_control_plane.core.services.ci.compose import compose_ci_workflows
from devops_control_plane.core.services.ci.ops import (
    ci_coverage,
    ci_status,
    ci_workflows,
    generate_ci_workflow,
    generate_lint_workflow,
    generate_terraform_workflow,
)

__all__ = [  # noqa: RUF022 — grouped by topic
    # ops — detect / observe / generate
    "ci_status",
    "ci_workflows",
    "ci_coverage",
    "generate_ci_workflow",
    "generate_lint_workflow",
    "generate_terraform_workflow",
    # compose — cross-domain orchestrator
    "compose_ci_workflows",
]
