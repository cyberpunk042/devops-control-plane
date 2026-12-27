"""Switching environments, and the vault commands on locked files.

Switching must never discard a change: it may only replace a file that is a
stale copy of something kept elsewhere.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from click.testing import CliRunner

from devops_control_plane.core.services.vault import activate_env, core, lock_vault, unlock_vault
from devops_control_plane.main import cli

PASSPHRASE = "test-passphrase"


@pytest.fixture(autouse=True)
def _reset_vault_state():
    core._session_passphrases.clear()
    core._failed_attempts = 0
    yield
    core._session_passphrases.clear()
    core._cancel_auto_lock_timer()


@pytest.fixture()
def project(tmp_path: Path) -> Path:
    (tmp_path / "project.yml").write_text(
        "name: shop\n"
        "environments:\n"
        "  - name: development\n"
        "    default: true\n"
        "  - name: staging\n"
    )
    (tmp_path / ".env").write_text("A=dev\n")
    (tmp_path / ".env.staging").write_text("A=staging\n")
    return tmp_path


@pytest.fixture()
def active(project: Path) -> Path:
    """The same project, with development active since a while."""
    (project / ".env.development").write_text("A=dev\n")
    (project / ".env.active").write_text("development")
    for path in project.glob(".env*"):
        os.utime(path, (1_000, 1_000))
    return project


def _edit(path: Path, text: str, at: int) -> None:
    path.write_text(text)
    os.utime(path, (at, at))


def _unlocked(root: Path, name: str) -> str:
    unlock_vault(root / name, PASSPHRASE)
    return (root / name).read_text()


class TestFirstSwitch:
    """No environment has been activated yet, so .env has no known name."""

    def test_saved_as_the_default_environment(self, project: Path) -> None:
        result = activate_env(project, "staging")

        assert result["saved_as"] == ".env.development"
        assert (project / ".env.development").read_text() == "A=dev\n"
        assert (project / ".env").read_text() == "A=staging\n"

        activate_env(project, "development")
        assert (project / ".env").read_text() == "A=dev\n"

    def test_locked_file_is_saved(self, project: Path) -> None:
        lock_vault(project / ".env", PASSPHRASE)
        result = activate_env(project, "staging")

        assert result["saved_as"] == ".env.development.vault"
        assert not (project / ".env.vault").exists()
        assert _unlocked(project, ".env.development") == "A=dev\n"

    def test_existing_default_file_is_not_overwritten(self, project: Path) -> None:
        (project / ".env.development").write_text("A=other\n")
        result = activate_env(project, "staging")

        assert result["saved_as"] == ".env.backup"
        assert (project / ".env.backup").read_text() == "A=dev\n"
        assert (project / ".env.development").read_text() == "A=other\n"

    def test_switch_to_the_default_keeps_a_different_env(self, project: Path) -> None:
        (project / ".env.development").write_text("A=other\n")
        activate_env(project, "development")

        assert (project / ".env").read_text() == "A=other\n"
        assert (project / ".env.backup").read_text() == "A=dev\n"

    def test_no_copy_when_already_saved(self, project: Path) -> None:
        (project / ".env.production").write_text("A=dev\n")
        result = activate_env(project, "staging")

        assert "saved_as" not in result
        assert not (project / ".env.development").exists()
        assert not (project / ".env.backup").exists()

    def test_backups_do_not_replace_each_other(self, project: Path) -> None:
        (project / "project.yml").unlink()
        (project / ".env.backup").write_text("A=older\n")
        result = activate_env(project, "staging")

        assert result["saved_as"] == ".env.backup-2"
        assert (project / ".env.backup").read_text() == "A=older\n"
        assert (project / ".env.backup-2").read_text() == "A=dev\n"

    def test_nothing_changes_when_the_target_is_missing(self, project: Path) -> None:
        assert "error" in activate_env(project, "production")
        assert (project / ".env").read_text() == "A=dev\n"
        assert not (project / ".env.active").exists()


class TestLaterSwitches:
    def test_edited_env_is_saved(self, active: Path) -> None:
        _edit(active / ".env", "A=edited\n", 2_000)
        result = activate_env(active, "staging")

        assert (active / ".env.development").read_text() == "A=edited\n"
        assert "backup" not in result

    def test_edited_environment_file_is_kept(self, active: Path) -> None:
        """The dashboard edits .env.development, even when it is active."""
        _edit(active / ".env.development", "A=dashboard\n", 2_000)
        result = activate_env(active, "staging")

        assert (active / ".env.development").read_text() == "A=dashboard\n"
        assert "backup" not in result

    def test_both_edited_keeps_both(self, active: Path) -> None:
        _edit(active / ".env.development", "A=dashboard\n", 2_000)
        _edit(active / ".env", "A=editor\n", 3_000)
        result = activate_env(active, "staging")

        assert (active / ".env.development").read_text() == "A=editor\n"
        assert result["backup"] == ".env.development.backup"
        assert (active / ".env.development.backup").read_text() == "A=dashboard\n"

    def test_locked_changes_come_back(self, active: Path) -> None:
        _edit(active / ".env", "A=edited\n", 2_000)
        lock_vault(active / ".env", PASSPHRASE)
        activate_env(active, "staging")

        assert not (active / ".env.development").exists(), "readable copy of a locked file"

        assert activate_env(active, "development")["state"] == "locked"
        assert _unlocked(active, ".env") == "A=edited\n"

    def test_environment_locked_in_the_dashboard_stays_locked(self, active: Path) -> None:
        lock_vault(active / ".env.development", PASSPHRASE)
        activate_env(active, "staging")

        assert not (active / ".env.development").exists()
        assert _unlocked(active, ".env.development") == "A=dev\n"

    def test_readable_and_locked_versions_are_separated(self, active: Path) -> None:
        """Earlier versions could leave both. Locking again would lose one."""
        staging = active / ".env.staging"
        lock_vault(staging, PASSPHRASE)
        _edit(staging, "A=stale\n", 1_000)
        result = activate_env(active, "staging")

        assert result["state"] == "locked"
        assert (active / result["backup"]).read_text() == "A=stale\n"
        assert _unlocked(active, ".env") == "A=staging\n"

    def test_round_trip_leaves_no_extra_files(self, active: Path) -> None:
        before = {p.name for p in active.iterdir()}
        for name in ("staging", "development", "staging", "development"):
            assert activate_env(active, name)["success"]
        assert {p.name for p in active.iterdir()} - {".state", ".gitignore"} == before


class TestCommandsOnLockedFiles:
    def _run(self, root: Path, *args: str):
        return CliRunner().invoke(cli, ["--config", str(root / "project.yml"), "vault", *args])

    @pytest.mark.parametrize("name", [".env", ".env.vault"])
    def test_unlock_accepts_either_name(self, project: Path, name: str) -> None:
        assert self._run(project, "lock", str(project / ".env"), "-p", PASSPHRASE).exit_code == 0

        result = self._run(project, "unlock", str(project / name), "-p", PASSPHRASE)

        assert result.exit_code == 0, result.output
        assert (project / ".env").read_text() == "A=dev\n"
        assert not (project / ".env.vault").exists()

    def test_unlock_with_a_wrong_passphrase(self, project: Path) -> None:
        lock_vault(project / ".env", PASSPHRASE)
        result = self._run(project, "unlock", str(project / ".env.vault"), "-p", "wrong-one")

        assert result.exit_code == 1
        assert "Wrong passphrase" in result.output
        assert (project / ".env.vault").exists()

    def test_unlock_without_a_vault(self, project: Path) -> None:
        result = self._run(project, "unlock", str(project / ".env.nothing"), "-p", PASSPHRASE)

        assert result.exit_code == 1
        assert "No vault file found" in result.output

    @pytest.mark.parametrize("name", [".env", ".env.vault"])
    def test_status_of_a_locked_file(self, project: Path, name: str) -> None:
        lock_vault(project / ".env", PASSPHRASE)
        result = self._run(project, "status", str(project / name))

        assert result.exit_code == 0, result.output
        assert ".env: locked" in result.output

    def test_status_of_readable_and_missing_files(self, project: Path) -> None:
        assert ".env: unlocked" in self._run(project, "status", str(project / ".env")).output
        assert "missing" in self._run(project, "status", str(project / ".env.nothing")).output

    def test_messages_name_the_files(self, project: Path) -> None:
        locked = self._run(project, "lock", str(project / ".env"), "-p", PASSPHRASE)
        assert "Vault file: .env.vault" in locked.output

        unlocked = self._run(project, "unlock", str(project / ".env"), "-p", PASSPHRASE)
        assert "Plaintext: .env\n" in unlocked.output

    def test_activate_says_where_the_file_went(self, project: Path) -> None:
        result = self._run(project, "activate", "staging")

        assert result.exit_code == 0, result.output
        assert ".env.development" in result.output
