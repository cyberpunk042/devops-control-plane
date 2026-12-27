"""
Finding modules that project.yml doesn't list, with or without a project.yml.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from devops_control_plane.core.config.stack_loader import discover_stacks
from devops_control_plane.core.models.project import ModuleRef
from devops_control_plane.core.services.detection import discover_modules, match_stack
from devops_control_plane.core.use_cases.detect import run_detect
from devops_control_plane.ui.web.server import create_app


def _write(root: Path, *files: str, **contents: str) -> None:
    for name in files:
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(contents.get(name, "x"))


def _found(root: Path, **kwargs) -> dict[str, str]:
    return {m.path: m.detected_stack for m in discover_modules(root, discover_stacks(), **kwargs)}


def test_root_folders_and_grouped_folders(tmp_path):
    _write(tmp_path, "requirements.txt", "web/package.json", "services/api/go.mod", "docs/a.md")
    assert _found(tmp_path) == {
        ".": "python", "web": "node", "services/api": "go", "docs": "markdown",
    }


def test_declared_modules_are_left_out_and_names_stay_unique(tmp_path):
    _write(tmp_path, "web/package.json", "api/web/go.mod")
    modules = discover_modules(
        tmp_path, discover_stacks(), [ModuleRef(name="web", path="./web/")],
    )
    assert [(m.name, m.path) for m in modules] == [("api-web", "api/web")]


@pytest.mark.parametrize("folder", ["node_modules/x", "tests/app", ".hidden/x", "vendor"])
def test_folders_that_hold_no_modules(tmp_path, folder):
    _write(tmp_path, f"{folder}/package.json")
    assert _found(tmp_path) == {}


def test_workspace_members_come_with_the_root(tmp_path):
    _write(tmp_path, "crates/a/Cargo.toml", "web/package.json")
    (tmp_path / "Cargo.toml").write_text("[workspace]\nmembers = ['crates/*']\n")
    assert _found(tmp_path) == {".": "rust", "web": "node"}


def test_python_packages_are_not_modules(tmp_path):
    _write(tmp_path, "requirements.txt", "app/__init__.py", "app/requirements.txt")
    assert _found(tmp_path) == {".": "python"}


def test_many_pages_are_one_site(tmp_path):
    _write(tmp_path, "webapp/a/index.html", "webapp/b/index.html")
    [module] = discover_modules(tmp_path, discover_stacks())
    assert (module.path, module.effective_stack) == ("webapp", "static-site")


def test_notes_are_documentation_only_in_docs_folders(tmp_path):
    _write(tmp_path, "docs/a.md", "backlog/a.md", "a.sh", "b.sh")
    assert _found(tmp_path) == {"docs": "markdown"}


# ── Plain Markdown ──────────────────────────────────────────────────


@pytest.mark.parametrize(("files", "stack"), [
    (["a.md", "sub/b.mdx", "x.png", "y.png", "z.png"], "markdown"),
    (["a.md", "run.sh"], None),
    (["a.md", "b.md", "Makefile"], "c"),
    ([], None),
])
def test_folder_of_markdown(tmp_path, files, stack):
    _write(tmp_path, *files)
    match = match_stack(tmp_path, discover_stacks())
    assert (match.name if match else None) == stack


@pytest.mark.parametrize(("capability", "code"), [("build", 0), ("serve", 1)])
def test_plain_markdown_has_nothing_to_build(tmp_path, capability, code):
    _write(tmp_path, "a.md")
    command = discover_stacks()["markdown"].get_capability(capability).command
    result = subprocess.run(["sh", "-c", command], cwd=tmp_path, capture_output=True, text=True)
    assert result.returncode == code
    assert "controlplane pages" in result.stdout + result.stderr


@pytest.mark.parametrize(("config", "expected"), [
    ("mkdocs.yml", "mkdocs build"), ("docusaurus.config.ts", "npx docusaurus build"),
])
def test_markdown_build_uses_the_site_generator(tmp_path, config, expected):
    _write(tmp_path, config)
    for tool in ("mkdocs", "npx"):
        fake = tmp_path / "bin" / tool
        fake.parent.mkdir(exist_ok=True)
        fake.write_text(f'#!/bin/sh\necho "{tool} $@"\n')
        fake.chmod(0o755)
    command = discover_stacks()["markdown"].get_capability("build").command
    result = subprocess.run(
        ["sh", "-c", command], cwd=tmp_path, capture_output=True, text=True,
        env={"PATH": f"{tmp_path / 'bin'}:/usr/bin:/bin"},
    )
    assert result.stdout.strip() == expected


# ── Use case and dashboard ──────────────────────────────────────────


def test_detect_reports_undeclared_modules(tmp_path):
    _write(tmp_path, "web/package.json", "api/go.mod")
    config = tmp_path / "project.yml"
    config.write_text("name: x\nmodules: [{name: web, path: web}]\n")
    detection = run_detect(config, save=False).detection
    assert [m.name for m in detection.modules] == ["web"]
    assert [m.name for m in detection.extra_detections] == ["api"]


def test_dashboard_detects_without_a_project_file(tmp_path):
    _write(tmp_path, "web/package.json")
    client = create_app(project_root=tmp_path).test_client()
    response = client.post("/api/detect")
    assert response.status_code == 200
    detection = response.get_json()["detection"]
    assert detection["modules"] == []
    assert [m["path"] for m in detection["extra_detections"]] == ["web"]
    assert not (tmp_path / ".state" / "current.json").exists()
