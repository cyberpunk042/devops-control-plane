"""
One Compose file per project, with services that can start together.
"""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml
from click.testing import CliRunner

from devops_control_plane.core.services.artifacts.discovery import detect_artifact_targets
from devops_control_plane.core.services.docker import generate as docker
from devops_control_plane.core.services.generators.compose import generate_compose
from devops_control_plane.core.services.wizard.setup_infra import setup_docker
from devops_control_plane.main import cli

NAMES = ["compose.yaml", "compose.yml", "docker-compose.yaml", "docker-compose.yml"]
THEIRS = "services: {theirs: {image: nginx}}\n"


def _services(root: Path, *modules: tuple[str, str, str]) -> dict:
    result = generate_compose(
        root, [{"name": n, "path": p, "stack_name": s} for n, p, s in modules],
    )
    assert result is not None
    return yaml.safe_load(result.content)["services"]


# ── One file ────────────────────────────────────────────────────────


@pytest.mark.parametrize("name", NAMES)
def test_command_keeps_the_existing_file(tmp_path, name):
    (tmp_path / name).write_text(THEIRS)
    (tmp_path / "requirements.txt").write_text("flask")
    config = tmp_path / "project.yml"
    config.write_text("name: x\nmodules: [{name: api, path: .}]\n")
    result = CliRunner().invoke(
        cli, ["--config", str(config), "docker", "generate", "compose", "--write"],
    )
    assert result.exit_code == 1
    assert f"File already exists: {name}" in result.output
    assert [p.name for p in tmp_path.glob("*compose*")] == [name]
    assert (tmp_path / name).read_text() == THEIRS


@pytest.mark.parametrize("name", NAMES)
def test_dashboard_wizards_use_the_existing_file(tmp_path, name):
    (tmp_path / name).write_text(THEIRS)
    spec = {"name": "web", "image": "nginx"}
    file = docker.generate_compose_from_wizard(tmp_path, [spec])["file"]
    assert file["path"] == name

    assert setup_docker(tmp_path, {"compose": True})["files_created"] == ["Dockerfile"]
    created = setup_docker(tmp_path, {"compose": True, "overwrite": True})["files_created"]
    assert created == ["Dockerfile", name]
    assert [p.name for p in tmp_path.glob("*compose*")] == [name]


def test_a_second_file_is_refused(tmp_path):
    (tmp_path / "compose.yaml").write_text(THEIRS)
    file = {"path": "docker-compose.yml", "content": "services: {}", "overwrite": True}
    result = docker.write_generated_file(tmp_path, file)
    assert "already has a Compose file: compose.yaml" in result["error"]
    assert not (tmp_path / "docker-compose.yml").exists()


@pytest.mark.parametrize("name", NAMES)
def test_artifacts_know_every_name(tmp_path, name):
    (tmp_path / name).write_text(THEIRS)
    [stack] = [t for t in detect_artifact_targets(tmp_path) if t["name"] == "compose-stack"]
    assert stack["detected_from"] == name


# ── Services that work ──────────────────────────────────────────────


def test_ports_and_environment(tmp_path):
    services = _services(
        tmp_path, ("api", "api", "python"), ("jobs", "jobs", "python-flask"), ("web", "web", "node"),
    )
    assert {n: s["ports"] for n, s in services.items()} == {
        "api": ["8000:8000"], "jobs": ["8001:8000"], "web": ["3000:3000"],
    }
    assert [n for n, s in services.items() if "environment" in s] == ["web"]


def test_modules_that_do_not_run_are_left_out(tmp_path):
    services = _services(
        tmp_path,
        ("docs", "docs", "markdown"), ("lib", "lib", "python-lib"), ("infra", "infra", "terraform"),
        ("scripts", "scripts", ""), ("api", "api", "go"),
    )
    assert list(services) == ["api"]


def test_unknown_stack_with_a_dockerfile(tmp_path):
    (tmp_path / "tool").mkdir()
    (tmp_path / "tool" / "Dockerfile").write_text("FROM scratch")
    assert _services(tmp_path, ("tool", "tool", ""))["tool"]["build"]["context"] == "./tool"


def test_each_service_builds_its_own_image(tmp_path):
    (tmp_path / "Dockerfile").write_text("FROM scratch")
    modules = [("api", "api", "python"), ("app", ".", "python")]
    contexts = {n: s["build"]["context"] for n, s in _services(tmp_path, *modules).items()}
    assert contexts == {"api": "./api", "app": "."}
    contexts = {n: s["build"]["context"] for n, s in _services(tmp_path, modules[0]).items()}
    assert contexts == {"api": "."}


def test_missing_dockerfile_is_pointed_out(tmp_path):
    result = generate_compose(tmp_path, [{"name": "api", "path": "api", "stack_name": "go"}])
    assert "controlplane docker generate dockerfile go" in result.content


def test_detected_stack_decides_the_port(tmp_path):
    (tmp_path / "package.json").write_text("{}")
    (tmp_path / "project.yml").write_text("name: x\nmodules: [{name: web, path: .}]\n")
    file = docker.generate_compose(tmp_path)["file"]
    assert yaml.safe_load(file["content"])["services"]["web"]["ports"] == ["3000:3000"]
