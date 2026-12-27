"""Private files never reach a commit made with ``git add .``."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from devops_control_plane.core.models.state import ProjectState
from devops_control_plane.core.persistence.audit import AuditWriter
from devops_control_plane.core.persistence.state_file import default_state_path, save_state
from devops_control_plane.core.services.backup.common import backup_dir_for
from devops_control_plane.core.services.git.ignore import ensure_ignored
from devops_control_plane.core.services.vault.env_ops import activate_env, create_env


def _untracked(root: Path) -> set[str]:
    out = subprocess.run(
        ["git", "status", "--porcelain", "-uall"], cwd=root, capture_output=True, text=True, check=True,
    ).stdout
    return {line[3:] for line in out.splitlines()}


@pytest.fixture()
def repo(tmp_path: Path) -> Path:
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    return tmp_path


def test_environments(repo: Path) -> None:
    (repo / ".gitignore").write_text(".env\n")
    create_env(repo / ".env")
    create_env(repo / ".env.staging")
    assert "success" in activate_env(repo, "staging")
    assert _untracked(repo) == {".gitignore"}
    assert (repo / ".gitignore").read_text().startswith(".env\n\n# Private files")


def test_a_project_without_gitignore(repo: Path) -> None:
    create_env(repo / ".env")
    assert _untracked(repo) == {".gitignore"}


def test_the_example_file_stays_visible(repo: Path) -> None:
    (repo / ".env.example").write_text("A=\n")
    create_env(repo / ".env")
    assert ".env.example" in _untracked(repo)


def test_nothing_changes_when_it_is_ignored_already(repo: Path) -> None:
    (repo / ".gitignore").write_text(".env*\n")
    assert not ensure_ignored(repo / ".env.staging")
    assert (repo / ".gitignore").read_text() == ".env*\n"


def test_without_a_repository_rules_are_added_once(tmp_path: Path) -> None:
    assert ensure_ignored(tmp_path / ".env.qa")
    assert not ensure_ignored(tmp_path / ".env.qa")
    assert ensure_ignored(tmp_path / ".env.active")
    assert (tmp_path / ".gitignore").read_text().count("Private files") == 1


def test_working_folders_ignore_themselves(repo: Path) -> None:
    save_state(ProjectState(), default_state_path(repo))
    AuditWriter(repo / "x" / ".state" / "audit.ndjson")
    folder = backup_dir_for(repo)
    (folder / "backup.tar.gz").write_text("x")
    assert _untracked(repo) == set()
