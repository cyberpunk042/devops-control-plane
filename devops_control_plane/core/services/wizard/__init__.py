"""
Wizard domain — public API.

Re-exports all public functions so consumers can do:

    from devops_control_plane.core.services.wizard import wizard_detect, wizard_setup, ...

Or import directly from submodules for narrower coupling:

    from devops_control_plane.core.services.wizard.detect import wizard_detect
    from devops_control_plane.core.services.wizard.setup_ci import setup_ci
"""

# ── Detection ───────────────────────────────────────────────────────
from devops_control_plane.core.services.wizard.detect import wizard_detect  # noqa: F401

# ── Dispatch + deletion ────────────────────────────────────────────
from devops_control_plane.core.services.wizard.dispatch import (  # noqa: F401
    delete_generated_configs,
    wizard_setup,
)
from devops_control_plane.core.services.wizard.setup_ci import setup_ci  # noqa: F401
from devops_control_plane.core.services.wizard.setup_dns import setup_dns  # noqa: F401

# ── Setup actions ──────────────────────────────────────────────────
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

# ── Validation ─────────────────────────────────────────────────────
from devops_control_plane.core.services.wizard.validate import (  # noqa: F401
    check_required_tools,
    validate_wizard_state,
)
