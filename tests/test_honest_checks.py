"""
A check that failed, or couldn't be done, never looks like a success.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest
from click.testing import CliRunner

from devops_control_plane.core.services.metrics import ops as metrics
from devops_control_plane.core.services.packages_svc import actions
from devops_control_plane.core.services.quality import ops as quality
from devops_control_plane.main import cli


@pytest.fixture
def answers(monkeypatch):
    """Make the next command answer: answers(stdout, returncode, stderr)."""
    calls: list[list[str]] = []

    def _set(stdout: str = "", returncode: int = 0, stderr: str = "") -> list[list[str]]:
        def run(args, **_):
            calls.append(args)
            return subprocess.CompletedProcess(args, returncode, stdout, stderr)

        monkeypatch.setattr(actions, "_run", run)
        monkeypatch.setattr(actions.shutil, "which", lambda name, **_: f"/bin/{name}")
        monkeypatch.setattr(actions, "_unavailable", lambda *_: None)
        monkeypatch.setattr(actions, "project_python", lambda _root: "python3")
        return calls

    return _set


# ── Packages ────────────────────────────────────────────────────────


def test_cargo_outdated_without_the_tool(tmp_path, monkeypatch, answers):
    answers()
    monkeypatch.setattr(actions.shutil, "which", lambda *_, **__: None)
    result = actions.package_outdated(tmp_path, manager="cargo")
    assert "cargo install cargo-outdated" in result["error"]


def test_cargo_outdated_in_a_workspace(tmp_path, answers):
    def crate(name, *deps):
        return json.dumps({
            "crate_name": name,
            "dependencies": [{"name": n, "project": p, "latest": x} for n, p, x in deps],
        })

    serde = ("serde", "1.0.1", "1.0.9")
    calls = answers(crate("a", serde) + "\n" + crate("b", serde, ("rand", "0.8.0", "0.9.0")) + "\n")
    result = actions.package_outdated(tmp_path, manager="cargo")
    assert "--workspace" in calls[0]
    assert [(d["name"], d["latest"]) for d in result["outdated"]] == [("rand", "0.9.0"), ("serde", "1.0.9")]


@pytest.mark.parametrize("check", [actions.package_outdated, actions.package_audit])
@pytest.mark.parametrize("stdout", [
    "", "not json", '{"error": {"code": "ENOLOCK", "summary": "needs a lockfile"}}',
])
def test_npm_failures(tmp_path, answers, check, stdout):
    answers(stdout, 1, "" if "error" in stdout else "npm broke")
    expected = "needs a lockfile" if "error" in stdout else "npm broke"
    assert check(tmp_path, manager="npm") == {"error": expected}


def test_npm_findings_are_not_failures(tmp_path, answers):
    answers('{"left-pad": {"current": "1.0.0", "wanted": "1.1.0", "latest": "1.3.0"}}', 1)
    assert actions.package_outdated(tmp_path, manager="npm")["count"] == 1
    answers("")
    assert actions.package_outdated(tmp_path, manager="npm")["count"] == 0
    answers('{"metadata": {"vulnerabilities": {"low": 1, "high": 2, "total": 3}}}', 1)
    assert actions.package_audit(tmp_path, manager="npm")["vulnerabilities"] == 3


@pytest.mark.parametrize("manager", ["pip", "cargo"])
def test_audits_that_fail(tmp_path, answers, manager):
    answers("", 2, "can't reach the database")
    assert actions.package_audit(tmp_path, manager=manager) == {"error": "can't reach the database"}


def test_health_does_not_reward_an_unknown(tmp_path, monkeypatch, answers):
    answers()
    (tmp_path / "Cargo.toml").write_text('[package]\nname = "x"\n')
    monkeypatch.setattr(actions.shutil, "which", lambda *_, **__: None)
    findings = metrics._probe_packages(tmp_path)["findings"]
    assert "Outdated packages not checked" in findings
    assert "All packages up to date" not in findings


# ── Quality ─────────────────────────────────────────────────────────

COMMANDS = [["check"], ["check", "--json"], ["lint"], ["typecheck"], ["test"], ["format"]]


@pytest.mark.parametrize("command", COMMANDS, ids=" ".join)
@pytest.mark.parametrize("code", [0, 1])
def test_quality_exit_code(tmp_path: Path, monkeypatch, command, code):
    (tmp_path / "project.yml").write_text("name: x\nmodules: [{name: app, path: ., stack: python}]\n")
    monkeypatch.setattr(quality.shutil, "which", lambda name, **_: f"/bin/{name}")
    monkeypatch.setattr(
        quality, "_run", lambda args, **_: subprocess.CompletedProcess(args, code, "output", ""),
    )
    args = ["--config", str(tmp_path / "project.yml"), "quality", *command]
    assert CliRunner().invoke(cli, args).exit_code == code
