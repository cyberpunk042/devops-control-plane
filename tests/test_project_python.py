"""
Python packages go into the project's environment, never the control plane's own.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest
from click.testing import CliRunner

from devops_control_plane.core.services.dependency_mgr import get_registry, venv_info
from devops_control_plane.core.services.dependency_mgr.pipeline import run_operation
from devops_control_plane.core.services.packages_svc import actions
from devops_control_plane.core.services.packages_svc.ops import _run
from devops_control_plane.main import cli


@pytest.fixture(autouse=True)
def private_environment(monkeypatch):
    """Run as an installed tool: in an environment that isn't the project's."""
    monkeypatch.setattr(sys, "prefix", "/opt/tool")
    monkeypatch.setattr(sys, "base_prefix", "/usr")
    for name in ("VIRTUAL_ENV", "CONDA_PREFIX", "CONDA_DEFAULT_ENV"):
        monkeypatch.delenv(name, raising=False)


def _venv(folder: Path, *, pip: bool = True, packages: str = "[]") -> str:
    """A fake environment. Its pip records its arguments in ``pip.log``."""
    python = folder / "bin" / "python"
    python.parent.mkdir(parents=True)
    python.write_text(
        f"""#!/bin/sh
[ "$1 $2" = "-m pip" ] || exit 1
{"" if pip else "exit 1"}
echo "$@" >> "{folder}/pip.log"
echo '{packages}'
"""
    )
    python.chmod(0o755)
    return str(python)


def _calls(folder: Path) -> list[str]:
    lines = (folder / "pip.log").read_text().splitlines()
    return [line for line in lines if line != "-m pip --version"]


# ── Which Python ────────────────────────────────────────────────────


def test_project_environment_wins_over_the_activated_one(tmp_path, monkeypatch):
    other = tmp_path / "other"
    activated = _venv(other)
    monkeypatch.setenv("VIRTUAL_ENV", str(other))
    assert venv_info.project_python(tmp_path) == activated
    own = _venv(tmp_path / ".venv")
    assert venv_info.project_python(tmp_path) == own


def test_conda_base_is_not_the_project(tmp_path, monkeypatch):
    python = _venv(tmp_path / "conda")
    monkeypatch.setenv("CONDA_PREFIX", str(tmp_path / "conda"))
    monkeypatch.setenv("CONDA_DEFAULT_ENV", "base")
    assert venv_info.project_python(tmp_path) is None
    monkeypatch.setenv("CONDA_DEFAULT_ENV", "work")
    assert venv_info.project_python(tmp_path) == python


def test_installed_without_an_environment(tmp_path, monkeypatch):
    """In a container, the system's Python is the project's too."""
    monkeypatch.setattr(sys, "base_prefix", sys.prefix)
    assert venv_info.project_python(tmp_path) == sys.executable


def test_target_defaults_to_the_project_environment(tmp_path):
    assert venv_info.detect_venvs(tmp_path)["default"] == "system"
    _venv(tmp_path / ".venv")
    info = venv_info.detect_venvs(tmp_path)
    assert (info["active"], info["default"]) == ("system", ".venv")


def test_similar_folder_name_is_not_active(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "prefix", str(tmp_path / ".venv-ft"))
    assert venv_info._is_active_venv(tmp_path / ".venv-ft")
    assert not venv_info._is_active_venv(tmp_path / ".venv")


# ── Which pip ───────────────────────────────────────────────────────


def test_environment_without_pip(tmp_path, monkeypatch):
    python = _venv(tmp_path / ".venv", pip=False)
    monkeypatch.setattr(venv_info.shutil, "which", lambda name: "/bin/uv")
    assert venv_info.pip_command(python, "uninstall", "-y", "flask") == [
        "uv", "pip", "uninstall", "--python", python, "flask",
    ]
    monkeypatch.setattr(venv_info.shutil, "which", lambda name: None)
    assert venv_info.pip_command(python, "list") == [
        sys.executable, "-m", "pip", "--python", python, "list",
    ]
    monkeypatch.setattr(venv_info, "_has_pip", lambda python: False)
    with pytest.raises(ValueError, match="ensurepip"):
        venv_info.pip_command(python, "list")


# ── Commands ────────────────────────────────────────────────────────


@pytest.mark.parametrize("command", ["install", "update", "outdated", "list", "audit"])
def test_no_environment_is_an_error(tmp_path, command):
    (tmp_path / "requirements.txt").write_text("flask")
    (tmp_path / "project.yml").write_text("name: x\n")
    result = CliRunner().invoke(
        cli, ["--config", str(tmp_path / "project.yml"), "packages", command],
    )
    assert result.exit_code == 1
    assert "python3 -m venv .venv" in result.output


def test_commands_use_the_project_environment(tmp_path):
    (tmp_path / "requirements.txt").write_text("flask")
    listed = [{"name": "flask", "version": "3.0"}]
    _venv(tmp_path / ".venv", packages=json.dumps(listed))
    assert actions.package_list(tmp_path)["packages"] == listed
    assert actions.package_outdated(tmp_path)["count"] == 1
    assert actions.package_install(tmp_path)["ok"]
    assert actions.package_update(tmp_path, package="flask")["ok"]
    assert _calls(tmp_path / ".venv") == [
        "-m pip list --format json",
        "-m pip list --outdated --exclude-editable --format json",
        "-m pip install -r requirements.txt",
        "-m pip install --upgrade flask",
    ]


def test_dashboard_operations_use_the_project_environment(tmp_path):
    (tmp_path / "requirements.txt").write_text("flask")

    def run(action, **kwargs):
        return list(run_operation(
            tmp_path, "pip:.", action, registry=get_registry(), **kwargs,
        ))

    [error] = run("install")
    assert error.type == "error" and "python3 -m venv" in error.message

    _venv(tmp_path / ".venv")
    other = _venv(tmp_path / "other")
    run("install")
    run("clean", packages=["flask"])
    run("install", target_python=other)
    assert _calls(tmp_path / ".venv") == [
        "-m pip install -r requirements.txt", "-m pip uninstall -y flask",
    ]
    assert _calls(tmp_path / "other") == ["-m pip install -r requirements.txt"]


def test_pip_leaves_other_ecosystems_alone(tmp_path, monkeypatch):
    (tmp_path / "Cargo.toml").write_text("")
    adapter = get_registry().get("cargo")
    monkeypatch.setattr(adapter, "is_available", lambda: True)
    events = list(run_operation(
        tmp_path, "cargo:.", "clean", registry=get_registry(), packages=["serde"],
    ))
    assert "isn't supported" in events[-1].message


def test_gradle_wrapper_is_enough(tmp_path, monkeypatch):
    (tmp_path / "build.gradle").write_text("")
    (tmp_path / "gradlew").write_text('#!/bin/sh\necho "wrapper $@"\n')
    (tmp_path / "gradlew").chmod(0o755)
    monkeypatch.setattr(actions.shutil, "which", lambda name: None)
    assert actions.package_install(tmp_path)["output"].startswith("wrapper dependencies")


def test_slow_command_is_a_failure(tmp_path):
    result = _run(["sleep", "5"], cwd=tmp_path, timeout=0.1)
    assert (result.returncode, result.stderr) == (124, "sleep took more than 0.1 seconds")
    assert isinstance(result, subprocess.CompletedProcess)
