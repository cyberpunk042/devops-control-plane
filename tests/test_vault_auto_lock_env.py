"""Auto-lock after a switch must use the passphrase of each environment.

.env holds a different environment after a switch. Encrypting it with the
passphrase of the previous one would shut its owner out.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from devops_control_plane.core.context import get_project_root, set_project_root
from devops_control_plane.core.services.secrets.env_ops import seed_environments
from devops_control_plane.core.services.vault import (
    activate_env,
    auto_lock,
    core,
    get_passphrase,
    lock_vault,
    register_passphrase,
    unlock_vault,
)


@pytest.fixture(autouse=True)
def _reset_vault_state():
    core._session_passphrases.clear()
    core._failed_attempts = 0
    yield
    core._session_passphrases.clear()
    core._cancel_auto_lock_timer()


@pytest.fixture()
def project(tmp_path: Path):
    previous = get_project_root()
    set_project_root(tmp_path)
    (tmp_path / "project.yml").write_text(
        "name: shop\nenvironments:\n  - name: development\n    default: true\n  - name: staging\n"
    )
    (tmp_path / ".env").write_text("A=dev\n")
    (tmp_path / ".env.staging").write_text("A=staging\n")
    yield tmp_path
    set_project_root(previous)


@pytest.fixture()
def active(project: Path) -> Path:
    (project / ".env.active").write_text("development")
    register_passphrase("dev-pass", project / ".env")
    return project


def _opens(root: Path, name: str, passphrase: str) -> str:
    unlock_vault(root / name, passphrase)
    return (root / name).read_text()


def test_the_new_environment_is_not_locked_with_the_old_passphrase(active: Path) -> None:
    activate_env(active, "staging")
    assert get_passphrase(active / ".env") is None

    auto_lock()

    assert (active / ".env").read_text() == "A=staging\n"
    assert _opens(active, ".env.development", "dev-pass") == "A=dev\n"


def test_switch_made_by_another_process(active: Path) -> None:
    """`controlplane vault activate` runs beside the server, which isn't told."""
    (active / ".env.development").write_text("A=dev\n")
    (active / ".env").write_text("A=staging\n")
    (active / ".env.active").write_text("staging")

    auto_lock()

    assert (active / ".env").read_text() == "A=staging\n"
    assert _opens(active, ".env.development", "dev-pass") == "A=dev\n"


def test_each_environment_keeps_its_passphrase(active: Path) -> None:
    activate_env(active, "staging")
    register_passphrase("staging-pass", active / ".env")

    auto_lock()

    assert _opens(active, ".env", "staging-pass") == "A=staging\n"
    assert _opens(active, ".env.development", "dev-pass") == "A=dev\n"


def test_passphrase_is_back_after_a_round_trip(active: Path) -> None:
    activate_env(active, "staging")
    activate_env(active, "development")
    auto_lock()

    assert _opens(active, ".env", "dev-pass") == "A=dev\n"


def test_the_passphrase_given_for_the_file_itself_wins(active: Path) -> None:
    (active / ".env.development").write_text("A=dev\n")
    register_passphrase("file-pass", active / ".env.development")
    activate_env(active, "staging")
    auto_lock()

    assert _opens(active, ".env.development", "file-pass") == "A=dev\n"


def test_a_new_passphrase_replaces_the_one_from_before_the_switch(active: Path) -> None:
    activate_env(active, "staging")
    lock_vault(active / ".env.development", "new-pass")
    unlock_vault(active / ".env.development", "new-pass")
    activate_env(active, "development")
    auto_lock()

    assert (active / ".env").exists(), "locked with a passphrase that was replaced"
    assert _opens(active, ".env.development", "new-pass") == "A=dev\n"


def test_first_switch(project: Path) -> None:
    register_passphrase("dev-pass", project / ".env")
    activate_env(project, "staging")
    auto_lock()

    assert (project / ".env").read_text() == "A=staging\n"
    assert _opens(project, ".env.development", "dev-pass") == "A=dev\n"


def test_first_activation_of_what_env_already_holds(project: Path) -> None:
    (project / ".env.development").write_text("A=dev\n")
    register_passphrase("dev-pass", project / ".env")
    activate_env(project, "development")
    auto_lock()

    assert _opens(project, ".env", "dev-pass") == "A=dev\n"


def test_naming_the_environments_keeps_auto_lock(project: Path) -> None:
    register_passphrase("dev-pass", project / ".env")
    seed_environments(project, ["development"], default="development")
    auto_lock()

    assert _opens(project, ".env", "dev-pass") == "A=dev\n"
