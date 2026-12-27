"""
Backward-compatibility shim — wizard validation.

All implementation has moved to ``devops_control_plane.core.services.wizard.validate``.
Import from the new location for new code.
"""

from devops_control_plane.core.services.wizard.validate import (  # noqa: F401
    check_required_tools,
    validate_wizard_state,
)
