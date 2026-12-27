"""
Backward-compatibility shim — wizard setup actions.

All implementation has moved to ``devops_control_plane.core.services.wizard.*``.
Import from the new locations for new code.
"""

# ── Setup actions ──────────────────────────────────────────────────
# ── Dispatch + deletion ────────────────────────────────────────────
from devops_control_plane.core.services.wizard.dispatch import (  # noqa: F401
    delete_generated_configs,
    wizard_setup,
)
from devops_control_plane.core.services.wizard.setup_ci import setup_ci  # noqa: F401
from devops_control_plane.core.services.wizard.setup_dns import setup_dns  # noqa: F401
from devops_control_plane.core.services.wizard.setup_git import (  # noqa: F401
    setup_git,
    setup_github,
)
from devops_control_plane.core.services.wizard.setup_infra import (  # noqa: F401
    setup_docker,
    setup_k8s,
    setup_pages,
    setup_terraform,
)
