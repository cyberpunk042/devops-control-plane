"""
Backward-compatibility shim — wizard operations (detection + helpers).

All implementation has moved to ``src.core.services.wizard.*``.
Import from the new locations for new code.
"""

from src.core.services.wizard.detect import wizard_detect  # noqa: F401

# ── Setup re-exports (previously re-exported here) ─────────────────
from src.core.services.wizard.dispatch import (  # noqa: F401
    delete_generated_configs,
    wizard_setup,
)
from src.core.services.wizard.setup_ci import setup_ci  # noqa: F401
from src.core.services.wizard.setup_dns import setup_dns  # noqa: F401
from src.core.services.wizard.setup_git import (  # noqa: F401
    setup_git,
    setup_github,
)
from src.core.services.wizard.setup_infra import (  # noqa: F401
    setup_docker,
    setup_k8s,
    setup_pages,
    setup_terraform,
)
