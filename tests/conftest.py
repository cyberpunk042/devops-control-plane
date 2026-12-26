"""
Shared test fixtures and configuration.
"""

from pathlib import Path

import pytest


@pytest.fixture(autouse=True)
def _isolate_process_singletons():
    """Undo the process-wide state an app or CLI invocation leaves behind.

    ``create_app()`` and the CLI install a global mediator and project root.
    Services such as K8s detection consult that mediator's index, so without
    a reset a test that built an app makes later tests read *its* project.
    """
    from devops_control_plane.core import context
    from devops_control_plane.core.services import mediator as mediator_pkg

    saved = (mediator_pkg.mediator, context.get_project_root())
    yield
    mediator_pkg.mediator, context._project_root = saved


@pytest.fixture
def project_root() -> Path:
    """Return the project root directory."""
    return Path(__file__).parent.parent


@pytest.fixture
def fixtures_dir() -> Path:
    """Return the test fixtures directory."""
    return Path(__file__).parent / "fixtures"


@pytest.fixture
def tmp_state_dir(tmp_path: Path) -> Path:
    """Return a temporary directory for state files."""
    state_dir = tmp_path / ".state"
    state_dir.mkdir()
    return state_dir
