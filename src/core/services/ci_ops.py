"""Backward-compat shim — real implementation in ci/ops.py."""
from src.core.services.ci.ops import (  # noqa: F401
    ci_coverage,
    ci_status,
    ci_workflows,
    generate_ci_workflow,
    generate_lint_workflow,
    generate_terraform_workflow,
)
