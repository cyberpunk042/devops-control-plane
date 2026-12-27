"""
Advice that fits the project: health, Docker Compose, site link.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from devops_control_plane.core.services.audit.l0_detection import detect_tools
from devops_control_plane.core.services.docker import common
from devops_control_plane.core.services.docker.detect import docker_status
from devops_control_plane.core.services.metrics import ops as metrics
from devops_control_plane.core.services.pages_builders.base import SegmentConfig
from devops_control_plane.core.services.pages_builders.docusaurus import DocusaurusBuilder
from devops_control_plane.core.services.security.posture import security_posture
from devops_control_plane.core.services.tool_requirements import check_required_tools
from devops_control_plane.core.services.wizard.detect import wizard_detect


def _project(root: Path, stack: str, *files: str) -> Path:
    (root / "project.yml").write_text(
        f"name: x\nmodules: [{{name: app, path: ., stack: {stack}}}]\n",
    )
    for name in files:
        (root / name).write_text("")
    return root


# ── Health ──────────────────────────────────────────────────────────


@pytest.mark.parametrize(("readme", "license_"), [
    ("README.md", "LICENSE"), ("readme.md", "license.txt"), ("Readme.rst", "COPYING"),
])
def test_structure_is_complete(tmp_path, readme, license_):
    probe = metrics._probe_structure(_project(tmp_path, "rust", readme, license_, ".gitignore"))
    assert (round(probe["score"], 6), probe["recommendations"]) == (1.0, [])


def test_structure_advice(tmp_path):
    assert metrics._probe_structure(_project(tmp_path, "python-cli"))["recommendations"] == [
        "Add README.md", "Add .gitignore", "Add LICENSE", "Add pyproject.toml",
    ]


@pytest.mark.parametrize(("stack", "manifest", "advice"), [
    ("java-maven", "pom.xml", []),
    ("java-gradle", "build.gradle", []),
    ("node", "package.json", ["Generate lock file for npm"]),
])
def test_lock_file_advice(tmp_path, monkeypatch, stack, manifest, advice):
    from devops_control_plane.core.services.packages_svc import ops

    monkeypatch.setattr(ops, "package_outdated", lambda _root: {"error": "not checked"})
    probe = metrics._probe_packages(_project(tmp_path, stack, manifest))
    assert probe["recommendations"] == advice


def test_no_python_tool_for_gradle(tmp_path):
    checks = security_posture(_project(tmp_path, "java-gradle", "build.gradle"))["checks"]
    assert "pip" not in str([c for c in checks if c["name"] == "Dependency audit"])


# ── Docker Compose ──────────────────────────────────────────────────


@pytest.fixture
def programs(tmp_path, monkeypatch):
    """Only these programs are installed."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    monkeypatch.setenv("PATH", str(bin_dir))

    def _programs(**scripts: str) -> None:
        for name, body in scripts.items():
            path = bin_dir / name.replace("_", "-")
            path.write_text(f"#!/bin/sh\n{body}\n")
            path.chmod(0o755)

    return _programs


def _compose_seen(root: Path) -> set[bool]:
    """Whether Compose is installed, according to everything that tells."""
    [tool] = [t for t in detect_tools() if t["id"] == "docker-compose"]
    missing = {t["id"] for t in docker_status(root)["missing_tools"]}
    needed = wizard_detect(root)["integrations"]["int:docker"]["tools_needed"]
    return {
        common.compose_installed(),
        tool["available"],
        not check_required_tools(["docker-compose"]),
        "docker-compose" not in missing,
        "docker-compose" not in needed,
    }


def test_compose_plugin(tmp_path, programs):
    programs(docker='echo "2.40.0"')
    assert _compose_seen(tmp_path) == {True}


def test_old_compose_alone(tmp_path, programs):
    programs(docker='[ "$1" != compose ]', docker_compose="exit 0")
    assert _compose_seen(tmp_path) == {False}


def test_no_docker(tmp_path, programs):
    assert _compose_seen(tmp_path) == {False}


def test_docker_that_doesnt_answer(programs, monkeypatch):
    def late(*args, **kwargs):
        raise subprocess.TimeoutExpired("docker", 5)

    programs(docker="")
    monkeypatch.setattr(common.subprocess, "run", late)
    assert not common.compose_installed()


# ── Site ────────────────────────────────────────────────────────────


@pytest.mark.parametrize(("config", "link"), [
    ({}, None),
    ({"repository": "github.com/acme/shop"}, "https://github.com/acme/shop"),
    ({"repository": "github.com/acme/shop", "features": {"github": False}}, None),
])
def test_site_link(tmp_path, monkeypatch, config, link):
    source = tmp_path / "docs"
    source.mkdir()
    (source / "README.md").write_text("# Hello\n")
    monkeypatch.chdir(tmp_path)
    segment = SegmentConfig(name="docs", source=str(source), builder="docusaurus", config=config)
    workspace = tmp_path / ".pages" / "docs"
    said = "\n".join(
        line for stage in ("source", "transform", "scaffold")
        for line in DocusaurusBuilder().run_stage(stage, segment, workspace)
    )
    written = (workspace / "docusaurus.config.ts").read_text()
    assert "href: ''" not in written
    assert ("label: 'GitHub'" in written) == (link is not None)
    if link:
        assert f"href: '{link}'" in written
    assert ("No repository address" in said) == (config == {})
