"""Health probes work on the command line, where there is no mediator."""

from __future__ import annotations

import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from devops_control_plane.core.services import mediator
from devops_control_plane.core.services.metrics import ops


@pytest.fixture()
def project(tmp_path: Path, monkeypatch) -> Path:
    monkeypatch.setattr(mediator, "mediator", None)
    monkeypatch.setattr(
        "devops_control_plane.core.services.packages_svc.ops.package_outdated",
        lambda *_a, **_k: {"ok": True, "count": 0},
    )
    (tmp_path / "project.yml").write_text("name: shop\n")
    (tmp_path / "pyproject.toml").write_text('[project]\nname = "shop"\nversion = "1"\n')
    (tmp_path / ".env").write_text("A=1\n")
    (tmp_path / ".env.example").write_text("A=\n")
    workflows = tmp_path / ".github/workflows"
    workflows.mkdir(parents=True)
    (workflows / "ci.yml").write_text(
        "name: CI\non: [push, pull_request]\njobs:\n  test:\n    runs-on: ubuntu-latest\n"
        "    steps:\n      - uses: actions/checkout@v4\n"
    )
    _git(tmp_path, "init", "-q", "-b", "main")
    _git(tmp_path, "add", ".")
    _git(tmp_path, "commit", "-q", "-m", "first")
    return tmp_path


def _git(root: Path, *args: str) -> None:
    identity = ["-c", "user.name=Test", "-c", "user.email=test@example.com"]
    subprocess.run(["git", "-C", str(root), *identity, *args], check=True)


def test_probes_look_at_the_project(project: Path) -> None:
    probes = ops.project_health(project)["probes"]

    assert not [f for p in probes.values() for f in p["findings"] if "error" in f.lower()]
    assert "No remote configured" in probes["git"]["findings"]
    assert "CI triggers on push + PR" in probes["ci"]["findings"]
    assert any("pyproject.toml" in f for f in probes["packages"]["findings"])
    assert ".env ↔ .env.example: in sync" in probes["env"]["findings"]


def test_a_remote_is_seen(project: Path) -> None:
    _git(project, "remote", "add", "origin", "https://example.com/shop.git")

    assert ops._probe_git(project)["findings"] == ["Clean, on main, remote configured"]


def test_the_server_still_uses_its_cache(project: Path, monkeypatch) -> None:
    asked = []

    def get(path: str) -> dict:
        asked.append(path)
        return {"data": {"error": "from the cache"}}

    monkeypatch.setattr(mediator, "mediator", SimpleNamespace(get=get))

    assert ops._probe_git(project)["findings"] == ["Not a git repository"]
    assert asked == ["devops.git"]
