"""
Installing Python projects — as a package, or from requirements.txt.

The shell commands run for real, with a fake ``pip`` that records its arguments.
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest
import yaml

from devops_control_plane.core.config.stack_loader import discover_stacks
from devops_control_plane.core.services.generators.github_workflow import generate_ci
from devops_control_plane.core.services.packages_svc import actions

REQUIREMENTS = {"requirements.txt": "flask"}
PACKAGE = {"pyproject.toml": '[project]\nname = "x"\n'}
TOOL_CONFIG = {"pyproject.toml": "[tool.ruff]\nline-length = 99\n"}

# files → whether requirements.txt should be installed
CASES = [
    (REQUIREMENTS, True),
    (REQUIREMENTS | TOOL_CONFIG, True),
    (REQUIREMENTS | PACKAGE, False),
    (REQUIREMENTS | {"pyproject.toml": "[tool.poetry]\n"}, False),
    (REQUIREMENTS | {"setup.py": ""}, False),
    (PACKAGE, False),
    ({"setup.py": ""}, False),
]
PIPFILE = {"Pipfile": "[packages]\n"}
# files → whether pipenv installs them
PIPFILE_CASES = [
    (PIPFILE, True),
    (PIPFILE | TOOL_CONFIG, True),
    (PIPFILE | REQUIREMENTS, False),
    (PIPFILE | PACKAGE, False),
]
PYTHON_STACKS = sorted(n for n in discover_stacks() if n.split("-")[0] == "python")


@pytest.fixture
def run_with_fake_pip(tmp_path: Path):
    """Run a shell command in a project and return the pip calls it made."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    log = tmp_path / "pip.log"
    for name in ("pip", "python", "pipenv"):
        fake = bin_dir / name
        prefix = "pipenv " if name == "pipenv" else ""
        fake.write_text(f'#!/bin/sh\necho "{prefix}$@" >> "{log}"\n')
        fake.chmod(0o755)
    project = tmp_path / "project"
    project.mkdir()

    def run(command: str, files: dict[str, str]) -> list[str]:
        for name, content in files.items():
            (project / name).write_text(content)
        subprocess.run(
            ["sh", "-ec", command],
            cwd=project,
            env={**os.environ, "PATH": f"{bin_dir}:{os.environ['PATH']}"},
            check=True,
            timeout=10,
        )
        return log.read_text().splitlines()

    return run


@pytest.mark.parametrize("stack", PYTHON_STACKS)
@pytest.mark.parametrize(("files", "from_requirements"), CASES)
def test_stack_install(run_with_fake_pip, stack, files, from_requirements):
    install = discover_stacks()[stack].get_capability("install")
    assert install is not None
    calls = run_with_fake_pip(install.command, files)
    assert len(calls) == 1
    if from_requirements:
        assert calls == ["install -r requirements.txt"]
    else:
        assert calls[0].startswith("install -e .")


@pytest.mark.parametrize(("files", "from_requirements"), CASES)
def test_generated_workflow_install(
    run_with_fake_pip, tmp_path, files, from_requirements,
):
    result = generate_ci(tmp_path, ["python"])
    assert result is not None
    jobs = yaml.safe_load(result.content)["jobs"]
    [command] = [
        step["run"]
        for job in jobs.values()
        for step in job["steps"]
        if step.get("name") == "Install dependencies"
    ]
    calls = run_with_fake_pip(command, files)
    assert ("install -r requirements.txt" in calls) == from_requirements
    assert any(c.startswith("install -e .") for c in calls) != from_requirements


@pytest.fixture
def venv(tmp_path):
    """Give the project an environment that has pip."""
    python = tmp_path / ".venv" / "bin" / "python"
    python.parent.mkdir(parents=True)
    python.write_text("#!/bin/sh\n")
    python.chmod(0o755)
    return python


@pytest.mark.parametrize("action", ["package_install", "package_update"])
@pytest.mark.parametrize(("files", "from_requirements"), CASES)
def test_package_actions(tmp_path, monkeypatch, venv, action, files, from_requirements):
    for name, content in files.items():
        (tmp_path / name).write_text(content)
    commands: list[list[str]] = []

    def fake_run(cmd, **_kwargs):
        commands.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

    monkeypatch.setattr(actions, "_run", fake_run)
    monkeypatch.setattr(actions.shutil, "which", lambda name: name)
    assert getattr(actions, action)(tmp_path, manager="pip")["ok"]
    target = ["-r", "requirements.txt"] if from_requirements else ["-e", "."]
    assert commands[0][:3] == [str(venv), "-m", "pip"]
    assert commands[0][-2:] == target


@pytest.mark.parametrize("stack", PYTHON_STACKS)
@pytest.mark.parametrize(("files", "with_pipenv"), PIPFILE_CASES)
def test_stack_install_pipfile(run_with_fake_pip, stack, files, with_pipenv):
    install = discover_stacks()[stack].get_capability("install")
    assert install is not None
    calls = run_with_fake_pip(install.command, files)
    assert (calls == ["pipenv install"]) == with_pipenv


@pytest.mark.parametrize("stack", PYTHON_STACKS)
def test_stack_install_setup_cfg_alone(tmp_path, stack):
    (tmp_path / "setup.cfg").write_text("[metadata]\nname = x\n")
    install = discover_stacks()[stack].get_capability("install")
    assert install is not None
    result = subprocess.run(
        ["sh", "-c", install.command], cwd=tmp_path, capture_output=True, text=True, timeout=10,
    )
    assert result.returncode == 1
    assert "Add a pyproject.toml" in result.stderr


def test_generated_workflow_installs_a_pipfile(run_with_fake_pip, tmp_path):
    result = generate_ci(tmp_path, ["python"])
    assert result is not None
    steps = yaml.safe_load(result.content)["jobs"]["python"]["steps"]
    [command] = [s["run"] for s in steps if s.get("name") == "Install dependencies"]
    assert "pipenv install --system --dev" in run_with_fake_pip(command, PIPFILE)
    # Without a file to look at, setup-python fails before the install
    [cache] = [s["with"]["cache-dependency-path"] for s in steps if "cache" in s.get("with", {})]
    assert "**/Pipfile*" in cache.split()


@pytest.mark.parametrize(("action", "command"), [
    ("package_install", ["pipenv", "install"]), ("package_update", ["pipenv", "update"]),
])
def test_package_actions_pipfile(tmp_path, monkeypatch, action, command):
    (tmp_path / "Pipfile").write_text("[packages]\n")
    commands: list[list[str]] = []

    def fake_run(cmd, **_kwargs):
        commands.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

    monkeypatch.setattr(actions, "_run", fake_run)
    monkeypatch.setattr(actions.shutil, "which", lambda name: name)
    assert getattr(actions, action)(tmp_path, manager="pip")["ok"]
    assert commands == [command]

    monkeypatch.setattr(actions.shutil, "which", lambda name: None if name == "pipenv" else name)
    assert "install pipenv" in getattr(actions, action)(tmp_path, manager="pip")["error"]


@pytest.mark.parametrize("action", ["package_install", "package_update"])
def test_package_actions_setup_cfg_alone(tmp_path, monkeypatch, action):
    (tmp_path / "setup.cfg").write_text("[metadata]\nname = x\n")
    monkeypatch.setattr(actions.shutil, "which", lambda name: name)
    assert "Add a pyproject.toml" in getattr(actions, action)(tmp_path, manager="pip")["error"]
