"""git_status tells staged, modified and untracked files apart."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from devops_control_plane.core.services.git.ops import git_status


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    for name in ("CHANGELOG.md", "README.md", "setup.cfg"):
        (tmp_path / name).write_text("one", encoding="utf-8")
    _git(tmp_path, "init", "-q")
    _git(tmp_path, "add", ".")
    _git(tmp_path, "commit", "-q", "-m", "first")
    return tmp_path


def _git(root: Path, *args: str) -> None:
    identity = ["-c", "user.name=Test", "-c", "user.email=test@example.com"]
    subprocess.run(["git", "-C", str(root), *identity, *args], check=True)


def test_the_first_file_keeps_its_name_and_isnt_staged(repo: Path) -> None:
    (repo / "CHANGELOG.md").write_text("two", encoding="utf-8")

    status = git_status(repo)
    assert (status["staged"], status["modified"]) == ([], ["CHANGELOG.md"])


def test_each_kind_of_change(repo: Path) -> None:
    for name in ("CHANGELOG.md", "README.md", "new.txt"):
        (repo / name).write_text("two", encoding="utf-8")
    _git(repo, "add", "README.md")

    status = git_status(repo)
    assert status["staged"] == ["README.md"]
    assert status["modified"] == ["CHANGELOG.md"]
    assert status["untracked"] == ["new.txt"]
    assert status["total_changes"] == 3


def test_a_clean_repository(repo: Path) -> None:
    status = git_status(repo)
    assert not status["dirty"]
    assert status["total_changes"] == 0
