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
PYTHON_STACKS = sorted(n for n in discover_stacks() if n.split("-")[0] == "python")


@pytest.fixture
def run_with_fake_pip(tmp_path: Path):
    """Run a shell command in a project and return the pip calls it made."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    log = tmp_path / "pip.log"
    for name in ("pip", "python"):
        fake = bin_dir / name
        fake.write_text(f'#!/bin/sh\necho "$@" >> "{log}"\n')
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


@pytest.mark.parametrize("action", ["package_install", "package_update"])
@pytest.mark.parametrize(("files", "from_requirements"), CASES)
def test_package_actions(tmp_path, monkeypatch, action, files, from_requirements):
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
    assert commands[0][-2:] == target
