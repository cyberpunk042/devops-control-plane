"""
Generated workflows run on the project's own branch and check its own folder.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
import yaml

from devops_control_plane.core.config.source_layout import code_path
from devops_control_plane.core.services.ci.compose import compose_ci_workflows
from devops_control_plane.core.services.generators.branches import branch_filter
from devops_control_plane.core.services.generators.github_workflow import (
    generate_ci,
    generate_docker_ci,
    generate_k8s_deploy_ci,
    generate_lint,
    generate_terraform_ci,
)
from devops_control_plane.core.services.git.ops import default_branch
from devops_control_plane.core.services.wizard.setup_ci import setup_ci


def _git(root: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args],
        cwd=root, check=True, capture_output=True,
    )


def _repo(root: Path, branch: str) -> Path:
    root.mkdir(exist_ok=True)
    _git(root, "init", "-q", "-b", branch)
    _git(root, "commit", "-q", "--allow-empty", "-m", "x")
    return root


def _branches(content: str) -> set[str]:
    triggers = yaml.safe_load(content)[True]  # YAML reads the key `on` as true
    return {b for t in triggers.values() for b in (t or {}).get("branches", [])}


# ── Default branch ──────────────────────────────────────────────────


def test_default_branch_of_the_remote(tmp_path):
    origin = _repo(tmp_path / "origin", "develop/v2")
    _git(origin, "branch", "main")
    _git(tmp_path, "clone", "-q", str(origin), "clone")
    _git(tmp_path / "clone", "checkout", "-q", "-b", "feature")
    assert default_branch(tmp_path / "clone") == "develop/v2"


@pytest.mark.parametrize("name", ["main", "master"])
def test_default_branch_without_a_remote(tmp_path, name):
    _repo(tmp_path, name)
    _git(tmp_path, "checkout", "-q", "-b", "feature")
    assert default_branch(tmp_path) == name


def test_default_branch_when_nothing_tells(tmp_path):
    assert default_branch(tmp_path) == "main"
    _git(tmp_path, "init", "-q", "-b", "trunk")
    assert default_branch(tmp_path) == "trunk"


def test_default_branch_is_not_the_one_in_progress(tmp_path):
    """A clone of one feature branch doesn't know the default one."""
    _repo(tmp_path, "feature")
    _git(tmp_path, "remote", "add", "origin", "https://example.com/x.git")
    assert default_branch(tmp_path) == "main"


@pytest.mark.parametrize("name", ["main", "1.20", "yes", "a, b", "release/1", "x: y", "#1"])
def test_branch_filter_is_yaml(name):
    assert yaml.safe_load(f"branches: {branch_filter(name)}") == {"branches": [name]}


# ── Source folder ───────────────────────────────────────────────────


def test_code_path(tmp_path):
    assert code_path(None) == "src/"
    assert code_path(tmp_path) == "."
    for name in ("app", "tools"):
        (tmp_path / name).mkdir()
        (tmp_path / name / "__init__.py").touch()
        assert code_path(tmp_path) == ("app/" if name == "app" else ".")
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "x.py").touch()
    assert code_path(tmp_path) == "src/"


# ── Workflows ───────────────────────────────────────────────────────

STATE = {
    "stack_names": ["python"],
    "docker_services": [{"name": "app"}],
    "deploy_config": {"method": "kubectl"},
    "terraform_config": {"provider": "aws"},
}


@pytest.fixture
def root(tmp_path: Path) -> Path:
    _repo(tmp_path, "trunk")
    (tmp_path / "app").mkdir()
    (tmp_path / "app" / "__init__.py").touch()
    return tmp_path


@pytest.mark.parametrize("generate", [generate_ci, generate_lint])
def test_generated_workflows(root, generate):
    content = generate(root, ["python"]).content
    assert _branches(content) == {"trunk"}
    assert "mypy app/ " in content


@pytest.mark.parametrize("strategy", ["unified", "split"])
def test_composed_workflows(root, strategy):
    files = compose_ci_workflows(STATE, strategy=strategy, project_root=root)
    assert len(files) == (1 if strategy == "unified" else 4)
    for file in files:
        assert _branches(file.content) == {"trunk"}, file.path
    assert "mypy app/ " in files[0].content


@pytest.mark.parametrize("file", [
    generate_docker_ci([{"name": "app"}], branch="trunk"),
    generate_k8s_deploy_ci({"method": "kubectl"}, branch="trunk"),
    generate_terraform_ci({"provider": "aws"}, branch="trunk"),
])
def test_single_workflows(file):
    assert _branches(file.content) == {"trunk"}


@pytest.mark.parametrize("data", [
    {"stacks": ["python"]}, {"test_cmd": "pytest", "lint": True, "typecheck": True, "lint_cmd": ""},
])
def test_setup_wizard(root, data):
    assert setup_ci(root, data)["ok"]
    content = (root / ".github/workflows/ci.yml").read_text()
    assert "trunk" in content and "master" not in content
    assert "mypy app/ " in content and "ruff check ." in content


def test_setup_wizard_keeps_the_answers(root):
    setup_ci(root, {"stacks": ["python"], "branches": "a, b"})
    workflow = yaml.safe_load((root / ".github/workflows/ci.yml").read_text())
    assert workflow.get("on", workflow.get(True))["push"]["branches"] == ["a", "b"]
