"""An audit waiting to be saved is only taken away once it is saved."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from devops_control_plane.core.services import audit_staging
from devops_control_plane.core.services.cdp_test.storage import check_suite_in_history
from devops_control_plane.core.services.ledger import ledger_ops
from devops_control_plane.core.services.ledger.worktree import GitIdentityError, LedgerError
from devops_control_plane.ui.web.server import create_app


def _git(root: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True)


@pytest.fixture
def root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A repository with a commit, and two audits to save. Git has no name nor email."""
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(tmp_path / "gitconfig"))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    for name in ("AUTHOR", "COMMITTER"):
        for what in ("NAME", "EMAIL"):
            monkeypatch.delenv(f"GIT_{name}_{what}", raising=False)
    monkeypatch.delenv("EMAIL", raising=False)
    (tmp_path / "gitconfig").write_text("[user]\n\tuseConfigOnly = true\n", encoding="utf-8")
    root = tmp_path / "shop"
    root.mkdir()
    (root / "project.yml").write_text("name: shop\n", encoding="utf-8")
    _git(root, "init", "-q")
    _git(root, "add", ".")
    _git(root, "-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-qm", "first")
    monkeypatch.setattr(audit_staging, "_make_snapshot_id", lambda card_key: f"{card_key}_1")
    for key in ("security", "docs"):
        audit_staging.stage_audit(root, key, "ok", 0.1, {"score": 90}, "fine")
    return root


def _pending(root: Path) -> set[str]:
    return {s["snapshot_id"] for s in audit_staging.list_pending(root)}


def _identify(root: Path) -> None:
    _git(root, "config", "user.name", "t")
    _git(root, "config", "user.email", "t@example.com")


def test_git_without_a_name(root: Path) -> None:
    with pytest.raises(GitIdentityError):
        audit_staging.save_audit(root, "security_1")
    assert _pending(root) == {"security_1", "docs_1"}

    response = create_app(project_root=root, mock_mode=True).test_client().post("/api/audits/save", json={})
    assert response.status_code == 400
    assert response.get_json()["needs"] == "git_identity"
    # The dashboard adds its own audits
    assert _pending(root) >= {"security_1", "docs_1"}

    _identify(root)
    saved, failed = audit_staging.save_all_pending(root)
    assert set(saved) >= {"security_1", "docs_1"} and failed == {}
    assert not _pending(root) & {"security_1", "docs_1"}
    assert ledger_ops.get_saved_audit(root, "security_1") is not None


def test_one_that_fails_stays_and_says_why(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _identify(root)
    save = ledger_ops.save_audit_snapshot

    def refuse_docs(project_root: Path, snapshot_id: str, data: dict) -> str:
        if snapshot_id == "docs_1":
            raise LedgerError("no space left")
        return save(project_root, snapshot_id, data)

    monkeypatch.setattr(ledger_ops, "save_audit_snapshot", refuse_docs)
    client = create_app(project_root=root, mock_mode=True).test_client()
    result = client.post("/api/audits/save", json={"snapshot_ids": ["docs_1", "security_1"]})
    assert result.status_code == 200
    assert result.get_json()["saved"] == ["security_1"]
    assert result.get_json()["failed"] == {"docs_1": "no space left"}
    assert _pending(root) & {"docs_1", "security_1"} == {"docs_1"}

    again = client.post("/api/audits/save", json={"snapshot_ids": ["docs_1"]})
    assert again.status_code == 500 and again.get_json()["error"] == "no space left"


def test_git_refuses_the_commit(root: Path) -> None:
    _identify(root)
    hook = root / ".git" / "hooks" / "commit-msg"
    hook.parent.mkdir(exist_ok=True)
    hook.write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
    hook.chmod(0o755)
    with pytest.raises(LedgerError, match="refused"):
        audit_staging.save_audit(root, "security_1")
    assert "security_1" in _pending(root)


def test_a_plain_ledger_folder_doesnt_commit_to_the_project(root: Path) -> None:
    _identify(root)
    (root / ".ledger").mkdir()
    (root / ".ledger" / "old.txt").write_text("x", encoding="utf-8")
    with pytest.raises(LedgerError, match="already exists"):
        audit_staging.save_audit(root, "security_1")
    log = subprocess.run(["git", "-C", str(root), "log", "--oneline"], capture_output=True, text=True).stdout
    assert log.count("\n") == 1
    assert "security_1" in _pending(root)


def test_history_without_git(tmp_path: Path) -> None:
    assert check_suite_in_history(tmp_path, "login") is False
