"""
Tests for the git-native ledger — models, worktree, and ledger operations.

These tests create isolated git repos in tmp directories and exercise
the full ledger workflow.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from devops_control_plane.core.services.ledger.models import Run, RunEvent, _make_run_id

# ═══════════════════════════════════════════════════════════════════════
#  Helpers
# ═══════════════════════════════════════════════════════════════════════


def _init_test_repo(path: Path) -> Path:
    """Create a minimal git repo with one commit (needed for HEAD)."""
    subprocess.run(["git", "init", str(path)], capture_output=True, check=True)
    subprocess.run(
        ["git", "-C", str(path), "config", "user.name", "Test User"],
        capture_output=True, check=True,
    )
    subprocess.run(
        ["git", "-C", str(path), "config", "user.email", "test@test.com"],
        capture_output=True, check=True,
    )
    # Create initial commit
    readme = path / "README.md"
    readme.write_text("# Test\n")
    subprocess.run(["git", "-C", str(path), "add", "."], capture_output=True, check=True)
    subprocess.run(
        ["git", "-C", str(path), "commit", "-m", "initial"],
        capture_output=True, check=True,
    )
    return path


# ═══════════════════════════════════════════════════════════════════════
#  Model Tests
# ═══════════════════════════════════════════════════════════════════════


class TestRunModel:
    """Tests for the Run Pydantic model."""

    def test_default_values(self):
        run = Run(type="detect")
        assert run.run_id == ""
        assert run.type == "detect"
        assert run.status == "ok"
        assert run.started_at != ""
        assert run.ended_at != ""

    def test_ensure_id_generates(self):
        run = Run(type="detect")
        run_id = run.ensure_id()
        assert run_id.startswith("run_")
        assert "_detect_" in run_id
        assert len(run_id) > 20

    def test_ensure_id_idempotent(self):
        run = Run(type="detect")
        id1 = run.ensure_id()
        id2 = run.ensure_id()
        assert id1 == id2

    def test_ensure_id_preserves_explicit(self):
        run = Run(run_id="my-custom-id", type="detect")
        assert run.ensure_id() == "my-custom-id"

    def test_tag_message_roundtrip(self):
        run = Run(type="apply", subtype="k8s:apply", status="ok", summary="Applied 3 resources")
        run.ensure_id()
        msg = run.to_tag_message()
        restored = Run.from_tag_message(msg)
        assert restored.run_id == run.run_id
        assert restored.type == "apply"
        assert restored.subtype == "k8s:apply"
        assert restored.summary == "Applied 3 resources"

    def test_tag_message_is_compact_json(self):
        run = Run(type="detect")
        run.ensure_id()
        msg = run.to_tag_message()
        # Should be valid JSON in a single line
        data = json.loads(msg)
        assert "run_id" in data
        assert "\n" not in msg

    def test_metadata_field(self):
        run = Run(type="detect", metadata={"scan_count": 42, "targets": ["api", "web"]})
        msg = run.to_tag_message()
        restored = Run.from_tag_message(msg)
        assert restored.metadata["scan_count"] == 42
        assert restored.metadata["targets"] == ["api", "web"]


class TestRunEvent:
    """Tests for the RunEvent model."""

    def test_event_defaults(self):
        event = RunEvent(seq=1, type="adapter:execute")
        assert event.seq == 1
        assert event.ts != ""
        assert event.detail == {}

    def test_event_serialization(self):
        event = RunEvent(
            seq=1, type="adapter:execute", adapter="shell",
            action_id="a-1", status="ok", duration_ms=142,
        )
        data = event.model_dump(mode="json")
        line = json.dumps(data)
        restored = json.loads(line)
        assert restored["adapter"] == "shell"
        assert restored["duration_ms"] == 142


class TestMakeRunId:
    """Tests for the run_id generator."""

    def test_format(self):
        run_id = _make_run_id("detect")
        parts = run_id.split("_")
        assert parts[0] == "run"
        assert "T" in parts[1]      # timestamp
        assert parts[2] == "detect"  # type
        assert len(parts[3]) == 4    # random suffix

    def test_uniqueness(self):
        ids = {_make_run_id("detect") for _ in range(100)}
        assert len(ids) == 100  # all unique

    def test_type_sanitization(self):
        run_id = _make_run_id("k8s:apply")
        assert ":" not in run_id
        assert "k8s-apply" in run_id


# ═══════════════════════════════════════════════════════════════════════
#  Worktree Tests
# ═══════════════════════════════════════════════════════════════════════


class TestWorktree:
    """Tests for worktree management."""

    def test_worktree_path(self, tmp_path: Path):
        from devops_control_plane.core.services.ledger.worktree import worktree_path
        wt = worktree_path(tmp_path)
        assert wt == tmp_path / ".ledger"

    def test_ensure_worktree_creates_branch_and_dir(self, tmp_path: Path):
        from devops_control_plane.core.services.ledger.worktree import ensure_worktree
        repo = _init_test_repo(tmp_path / "repo")
        wt = ensure_worktree(repo)
        assert wt.is_dir()
        assert (wt / ".git").exists()

        # Branch should exist
        r = subprocess.run(
            ["git", "-C", str(repo), "rev-parse", "--verify", "refs/heads/ledger"],
            capture_output=True, text=True,
        )
        assert r.returncode == 0

    def test_ensure_worktree_idempotent(self, tmp_path: Path):
        from devops_control_plane.core.services.ledger.worktree import ensure_worktree
        repo = _init_test_repo(tmp_path / "repo")
        wt1 = ensure_worktree(repo)
        wt2 = ensure_worktree(repo)
        assert wt1 == wt2
        assert wt1.is_dir()

    def test_ensure_worktree_adds_gitignore(self, tmp_path: Path):
        from devops_control_plane.core.services.ledger.worktree import ensure_worktree
        repo = _init_test_repo(tmp_path / "repo")
        ensure_worktree(repo)
        gitignore = repo / ".gitignore"
        assert gitignore.is_file()
        content = gitignore.read_text()
        assert ".ledger/" in content

    def test_ensure_worktree_preserves_existing_gitignore(self, tmp_path: Path):
        from devops_control_plane.core.services.ledger.worktree import ensure_worktree
        repo = _init_test_repo(tmp_path / "repo")
        gitignore = repo / ".gitignore"
        gitignore.write_text("node_modules/\n.env\n")
        ensure_worktree(repo)
        content = gitignore.read_text()
        assert "node_modules/" in content
        assert ".env" in content
        assert ".ledger/" in content

    def test_create_run_tag(self, tmp_path: Path):
        from devops_control_plane.core.services.ledger.worktree import (
            create_run_tag,
            current_head_sha,
            list_run_tags,
            read_tag_message,
        )
        repo = _init_test_repo(tmp_path / "repo")
        head = current_head_sha(repo)
        assert head is not None

        ok = create_run_tag(repo, "scp/run/test-run-1", head, message='{"type":"detect"}')
        assert ok is True

        tags = list_run_tags(repo)
        assert "scp/run/test-run-1" in tags

        msg = read_tag_message(repo, "scp/run/test-run-1")
        assert msg is not None
        assert "detect" in msg

    def test_current_user(self, tmp_path: Path):
        from devops_control_plane.core.services.ledger.worktree import current_user
        repo = _init_test_repo(tmp_path / "repo")
        user = current_user(repo)
        assert user == "Test User"


# ═══════════════════════════════════════════════════════════════════════
#  Ledger Operations Tests
# ═══════════════════════════════════════════════════════════════════════


class TestLedgerOps:
    """Tests for the ledger business logic — audit snapshots on the branch."""

    def test_save_and_list(self, tmp_path: Path):
        """Save a snapshot, list its metadata, read the full body back."""
        from devops_control_plane.core.services.ledger.ledger_ops import (
            get_saved_audit,
            list_saved_audits,
            save_audit_snapshot,
        )
        repo = _init_test_repo(tmp_path / "repo")

        assert save_audit_snapshot(repo, "security_1", _snapshot("security_1")) == "security_1"

        listed = list_saved_audits(repo)
        assert [s["snapshot_id"] for s in listed] == ["security_1"]
        assert listed[0]["card_key"] == "security"
        assert listed[0]["summary"] == "2 findings"
        assert "data" not in listed[0]  # metadata only

        full = get_saved_audit(repo, "security_1")
        assert full is not None
        assert full["data"] == {"findings": [1, 2]}

    def test_snapshot_committed_and_tagged(self, tmp_path: Path):
        """The snapshot is committed on the ledger branch, the tag is on HEAD."""
        from devops_control_plane.core.services.ledger.ledger_ops import save_audit_snapshot
        from devops_control_plane.core.services.ledger.worktree import (
            current_head_sha,
            read_tag_message,
        )
        repo = _init_test_repo(tmp_path / "repo")
        save_audit_snapshot(repo, "security_1", _snapshot("security_1"))

        r = subprocess.run(
            ["git", "-C", str(repo), "show", "ledger:audits/security_1.json"],
            capture_output=True, text=True, check=True,
        )
        assert json.loads(r.stdout)["card_key"] == "security"

        tag = "scp/audit/security_1"
        r = subprocess.run(
            ["git", "-C", str(repo), "rev-parse", f"{tag}^{{commit}}"],
            capture_output=True, text=True, check=True,
        )
        assert r.stdout.strip() == current_head_sha(repo)
        message = read_tag_message(repo, tag)
        assert message is not None
        assert json.loads(message)["snapshot_id"] == "security_1"

    def test_get_saved_audit_not_found(self, tmp_path: Path):
        """Unknown snapshot → None."""
        from devops_control_plane.core.services.ledger.ledger_ops import get_saved_audit
        repo = _init_test_repo(tmp_path / "repo")
        assert get_saved_audit(repo, "nonexistent") is None

    def test_list_saved_audits_newest_first_and_limited(self, tmp_path: Path):
        from devops_control_plane.core.services.ledger.ledger_ops import (
            list_saved_audits,
            save_audit_snapshot,
        )
        repo = _init_test_repo(tmp_path / "repo")
        for i in range(4):
            sid = f"security_20260101_00000{i}"
            save_audit_snapshot(repo, sid, _snapshot(sid))
        ids = [s["snapshot_id"] for s in list_saved_audits(repo, n=2)]
        assert ids == ["security_20260101_000003", "security_20260101_000002"]

    def test_delete_saved_audit(self, tmp_path: Path):
        """Delete removes the file, the tag, and is False the second time."""
        from devops_control_plane.core.services.ledger.ledger_ops import (
            delete_saved_audit,
            get_saved_audit,
            save_audit_snapshot,
        )
        from devops_control_plane.core.services.ledger.worktree import read_tag_message
        repo = _init_test_repo(tmp_path / "repo")
        save_audit_snapshot(repo, "security_1", _snapshot("security_1"))

        assert delete_saved_audit(repo, "security_1") is True
        assert get_saved_audit(repo, "security_1") is None
        assert read_tag_message(repo, "scp/audit/security_1") is None
        assert delete_saved_audit(repo, "security_1") is False

    def test_ensure_ledger_idempotent(self, tmp_path: Path):
        """ensure_ledger can be called multiple times safely."""
        from devops_control_plane.core.services.ledger.ledger_ops import ensure_ledger
        repo = _init_test_repo(tmp_path / "repo")
        p1 = ensure_ledger(repo)
        p2 = ensure_ledger(repo)
        assert p1 == p2
        assert p1.is_dir()


def _snapshot(snapshot_id: str) -> dict:
    return {
        "snapshot_id": snapshot_id,
        "card_key": "security",
        "status": "ok",
        "summary": "2 findings",
        "iso": "2026-01-01T00:00:00+00:00",
        "data": {"findings": [1, 2]},
    }


# ═══════════════════════════════════════════════════════════════════════
#  Run History Tests — runs live in .state/runs.jsonl, not on the ledger
# ═══════════════════════════════════════════════════════════════════════


class TestRunHistory:
    """Tests for tracked_run() and the local run history."""

    def test_record_and_list(self, tmp_path: Path):
        """Record a run and list it back."""
        from devops_control_plane.core.services.run_tracker import load_runs, tracked_run
        repo = _init_test_repo(tmp_path / "repo")

        with tracked_run(repo, "scan", "scan:full", summary="Full scan") as run:
            pass

        assert run["run_id"].startswith("run_")
        assert "_scan_" in run["run_id"]
        runs = load_runs(repo)
        assert [r["run_id"] for r in runs] == [run["run_id"]]
        assert runs[0]["type"] == "scan"
        assert runs[0]["subtype"] == "scan:full"
        assert runs[0]["summary"] == "Full scan"
        assert runs[0]["status"] == "ok"

    def test_run_file_on_disk(self, tmp_path: Path):
        """Runs are JSON lines under .state/ and leave the git ledger alone."""
        from devops_control_plane.core.services.ledger.worktree import list_run_tags, worktree_path
        from devops_control_plane.core.services.run_tracker import tracked_run
        repo = _init_test_repo(tmp_path / "repo")

        with tracked_run(repo, "scan", "scan:full"):
            pass

        lines = (repo / ".state" / "runs.jsonl").read_text().splitlines()
        assert len(lines) == 1
        assert json.loads(lines[0])["type"] == "scan"
        assert not worktree_path(repo).exists()
        assert list_run_tags(repo) == []

    def test_fills_code_ref_and_user(self, tmp_path: Path):
        """code_ref comes from HEAD and user from git config."""
        from devops_control_plane.core.services.ledger.worktree import current_head_sha
        from devops_control_plane.core.services.run_tracker import get_run_local, tracked_run
        repo = _init_test_repo(tmp_path / "repo")

        with tracked_run(repo, "scan", "scan:full") as run:
            pass

        loaded = get_run_local(repo, run["run_id"])
        assert loaded is not None
        assert loaded["code_ref"] == current_head_sha(repo)
        assert loaded["user"] == "Test User"

    def test_failure_is_recorded_and_reraised(self, tmp_path: Path):
        from devops_control_plane.core.services.run_tracker import load_runs, tracked_run
        repo = _init_test_repo(tmp_path / "repo")

        with pytest.raises(RuntimeError, match="boom"):
            with tracked_run(repo, "deploy", "deploy:k8s"):
                raise RuntimeError("boom")

        (run,) = load_runs(repo)
        assert run["status"] == "failed"
        assert run["summary"] == "boom"

    def test_failure_keeps_a_given_summary(self, tmp_path: Path):
        from devops_control_plane.core.services.run_tracker import load_runs, tracked_run
        repo = _init_test_repo(tmp_path / "repo")

        with pytest.raises(RuntimeError, match="boom"):
            with tracked_run(repo, "script", "script:x", summary="Nightly report"):
                raise RuntimeError("boom")

        assert load_runs(repo)[0]["summary"] == "Nightly report: boom"

    def test_run_tracked_route(self, tmp_path: Path):
        """The decorator records the route's result and returns the run id."""
        from flask import Flask, jsonify

        from devops_control_plane.core.services.run_tracker import get_run_local, run_tracked
        repo = _init_test_repo(tmp_path / "repo")
        app = Flask(__name__)
        app.config["PROJECT_ROOT"] = repo

        @app.route("/ok")
        @run_tracked("git", "git:commit")
        def ok():
            return jsonify({"ok": True, "summary": "Committed", "hash": "abc"})

        @app.route("/bad")
        @run_tracked("git", "git:push")
        def bad():
            return jsonify({"ok": False, "error": "no remote"}), 400

        good = get_run_local(repo, app.test_client().get("/ok").get_json()["run_id"])
        assert good is not None
        assert (good["status"], good["summary"]) == ("ok", "Committed")
        assert good["metadata"] == {"hash": "abc"}

        response = app.test_client().get("/bad")
        assert response.status_code == 400
        failed = get_run_local(repo, response.get_json()["run_id"])
        assert failed is not None
        assert (failed["status"], failed["summary"]) == ("failed", "no remote")

    def test_get_run_not_found(self, tmp_path: Path):
        """Unknown run_id → None, also when nothing was ever recorded."""
        from devops_control_plane.core.services.run_tracker import get_run_local
        repo = _init_test_repo(tmp_path / "repo")
        assert get_run_local(repo, "nonexistent-run-id") is None

    def test_newest_first_and_limited(self, tmp_path: Path):
        from devops_control_plane.core.services.run_tracker import load_runs, tracked_run
        repo = _init_test_repo(tmp_path / "repo")

        ids = []
        for i in range(5):
            with tracked_run(repo, "scan", f"scan:{i}") as run:
                ids.append(run["run_id"])

        assert [r["run_id"] for r in load_runs(repo, n=3)] == ids[:1:-1]

    def test_publishes_lifecycle_events(self, tmp_path: Path):
        """run:started and run:completed reach the event bus."""
        from devops_control_plane.core.services.event_bus import bus
        from devops_control_plane.core.services.run_tracker import tracked_run
        repo = _init_test_repo(tmp_path / "repo")

        with tracked_run(repo, "scan", "scan:full", summary="Bus test") as run:
            pass

        with bus._lock:
            events = [e for e in bus._buffer if e.get("key") == run["run_id"]]
        assert [e["type"] for e in events] == ["run:started", "run:completed"]
        assert events[1]["data"]["summary"] == "Bus test"
        assert events[1]["data"]["status"] == "ok"


# ═══════════════════════════════════════════════════════════════════════
#  Push / Pull Tests (with local bare remote)
# ═══════════════════════════════════════════════════════════════════════


def _init_repo_with_remote(tmp_path: Path) -> tuple[Path, Path]:
    """Create a repo + a bare remote and link them.

    Returns (repo_path, bare_remote_path).
    """
    bare = tmp_path / "remote.git"
    subprocess.run(["git", "init", "--bare", str(bare)], capture_output=True, check=True)

    repo = _init_test_repo(tmp_path / "repo")
    subprocess.run(
        ["git", "-C", str(repo), "remote", "add", "origin", str(bare)],
        capture_output=True, check=True,
    )
    # Push main branch so remote has something
    subprocess.run(
        ["git", "-C", str(repo), "push", "-u", "origin", "HEAD"],
        capture_output=True, check=True,
    )
    return repo, bare


class TestPushPull:
    """Tests for push/pull with a local bare remote."""

    def test_push_ledger(self, tmp_path: Path):
        """push_ledger pushes the ledger branch to origin."""
        from devops_control_plane.core.services.ledger.ledger_ops import (
            push_ledger,
            save_audit_snapshot,
        )
        repo, bare = _init_repo_with_remote(tmp_path)
        save_audit_snapshot(repo, "security_1", _snapshot("security_1"))

        assert push_ledger(repo) is True

        # The remote's ledger branch carries the snapshot
        r = subprocess.run(
            ["git", "-C", str(bare), "show", "ledger:audits/security_1.json"],
            capture_output=True, text=True,
        )
        assert r.returncode == 0, r.stderr
        assert json.loads(r.stdout)["snapshot_id"] == "security_1"

    def test_first_push_is_not_a_conflict(self, tmp_path: Path, monkeypatch):
        """A remote without a ledger branch must not raise a rebase conflict."""
        from devops_control_plane.core.services.event_bus import bus
        from devops_control_plane.core.services.ledger import worktree
        from devops_control_plane.core.services.ledger.ledger_ops import (
            push_ledger,
            save_audit_snapshot,
        )
        monkeypatch.setattr(worktree, "_rebase_fail_ts", 0)
        published: list[str] = []
        monkeypatch.setattr(bus, "publish", lambda t, **_kw: published.append(t))
        repo, _bare = _init_repo_with_remote(tmp_path)
        save_audit_snapshot(repo, "security_1", _snapshot("security_1"))

        assert push_ledger(repo) is True
        assert "ledger:conflict" not in published
        assert worktree._rebase_fail_ts == 0  # no sync cooldown either

    def test_pull_ledger_from_remote(self, tmp_path: Path):
        """Pull snapshots saved by another clone."""
        from devops_control_plane.core.services.ledger.ledger_ops import (
            get_saved_audit,
            pull_ledger,
            push_ledger,
            save_audit_snapshot,
        )
        from devops_control_plane.core.services.ledger.worktree import ensure_worktree

        # Clone 1: save and push
        repo1, bare = _init_repo_with_remote(tmp_path)
        save_audit_snapshot(repo1, "security_1", _snapshot("security_1"))
        push_ledger(repo1)

        # Clone 2: fresh clone from the same bare remote
        repo2 = tmp_path / "clone2"
        subprocess.run(
            ["git", "clone", str(bare), str(repo2)],
            capture_output=True, check=True,
        )
        subprocess.run(
            ["git", "-C", str(repo2), "config", "user.name", "Clone2 User"],
            capture_output=True, check=True,
        )
        subprocess.run(
            ["git", "-C", str(repo2), "config", "user.email", "clone2@test.com"],
            capture_output=True, check=True,
        )

        # Pull ledger into clone 2
        ensure_worktree(repo2)
        assert pull_ledger(repo2) is True

        # Clone 2 should see the snapshot from clone 1
        found = get_saved_audit(repo2, "security_1")
        assert found is not None, "Snapshot not found in clone 2"
        assert found["summary"] == "2 findings"
