"""Links of a page keep working once the page is in a site."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
import yaml

from devops_control_plane.core.services.pages_builders import SegmentConfig
from devops_control_plane.core.services.pages_builders.docusaurus import DocusaurusBuilder

GITHUB = "https://github.com/me/shop"


@pytest.fixture
def project(tmp_path: Path) -> Path:
    files = {
        "src/README.md": "# Code",
        "src/core/README.md": "# Core",
        "src/core/audit/README.md": "# Audit",
        "src/core/main.py": "",
        "docs/README.md": "# Docs",
        "docs/VAULT.md": "# Vault",
        "docs/images/a b.png": "",
        "LICENSE": "",
    }
    for name, text in files.items():
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text(text, encoding="utf-8")
    _configure(tmp_path, GITHUB)
    return tmp_path


def _configure(project: Path, repository: str) -> None:
    (project / "project.yml").write_text(yaml.safe_dump({
        "name": "shop",
        "repository": repository,
        "modules": [{"name": "core", "path": "src/core"}],
        "smart_folders": [{
            "name": "code", "target": "code",
            "sources": [{"path": "src", "pattern": "**/README.md"}],
        }],
    }), encoding="utf-8")


def _page(project: Path, segment: str, source: str, link: str) -> str:
    """The link, as it is in the site after building the page made from source."""
    file = project / source
    file.write_text(f"{file.read_text(encoding='utf-8')}\n\nBEGIN {link} END\n", encoding="utf-8")

    workspace = project / ".pages" / segment
    config = SegmentConfig(
        name=segment, source=str(project / segment), builder="docusaurus", path=f"/{segment}",
    )
    builder = DocusaurusBuilder()
    for stage in ("source", "transform"):
        list(builder.run_stage(stage, config, workspace))
    pages = [p.read_text(encoding="utf-8") for p in (workspace / "docs").rglob("*.mdx")]
    [text] = [p for p in pages if "BEGIN" in p]
    return text.split("BEGIN ")[1].split(" END")[0]


@pytest.mark.parametrize(("link", "expected"), [
    # README.md is the main page of its folder
    ("[a](audit/README.md)", "[a](audit/index.mdx)"),
    ("[a](audit/README.md#scores)", "[a](audit/index.mdx#scores)"),
    ("[a](audit/)", "[a](audit/index.mdx)"),
    ('[a](./audit/README.md "Title")', '[a](audit/index.mdx "Title")'),
    # Not a page of this site
    ("[a](main.py#L3)", f"[a]({GITHUB}/blob/HEAD/src/core/main.py#L3)"),
    ("[a](../../docs/VAULT.md)", f"[a]({GITHUB}/blob/HEAD/docs/VAULT.md)"),
    ("[a](../../docs)", f"[a]({GITHUB}/tree/HEAD/docs)"),
])
def test_smart_folder(project: Path, link: str, expected: str) -> None:
    assert _page(project, "code", "src/core/README.md", link) == expected


@pytest.mark.parametrize(("link", "expected"), [
    ("[a](VAULT.md#environments)", "[a](VAULT.mdx#environments)"),
    ("[a](images/)", f"[a]({GITHUB}/tree/HEAD/docs/images)"),
    ("[a](../LICENSE)", f"[a]({GITHUB}/blob/HEAD/LICENSE)"),
    ("[`a` [b]](../LICENSE)", f"[`a` [b]]({GITHUB}/blob/HEAD/LICENSE)"),
    # In the site already
    ("![a](images/a%20b.png)", "![a](images/a%20b.png)"),
    ("[a](images/a%20b.png)", "[a](images/a%20b.png)"),
    # Nothing to link to
    ("[a](missing.txt)", "[a](missing.txt)"),
    ("[a](../../outside.txt)", "[a](../../outside.txt)"),
    # Not relative
    ("[a](https://example.com/LICENSE)", "[a](https://example.com/LICENSE)"),
    ("[a](mailto:me@example.com)", "[a](mailto:me@example.com)"),
    ("[a](#here)", "[a](#here)"),
    # Examples of Markdown
    ("`[a](VAULT.md)`", "`[a](VAULT.md)`"),
    ("\n```md\n[a](VAULT.md)\n```\n", "\n```md\n[a](VAULT.md)\n```\n"),
])
def test_docs_folder(project: Path, link: str, expected: str) -> None:
    assert _page(project, "docs", "docs/README.md", link) == expected


def test_repository_elsewhere_than_github(project: Path) -> None:
    _configure(project, "https://git.example.com/me/shop")
    assert _page(project, "docs", "docs/README.md", "[a](../LICENSE)") == "[a](../LICENSE)"


def test_a_token_in_the_git_remote_isnt_published(tmp_path: Path, monkeypatch) -> None:
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    subprocess.run([
        "git", "-C", str(tmp_path), "remote", "add", "origin",
        "https://me:secret-token@github.com/me/shop.git",
    ], check=True)
    monkeypatch.chdir(tmp_path)
    segment = SegmentConfig(name="docs", source=str(tmp_path), builder="docusaurus", path="/docs")

    assert DocusaurusBuilder()._detect_repo_url(segment) == GITHUB
