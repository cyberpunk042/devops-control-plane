"""Tests for the ``controlplane pages`` commands against the real engine."""

from __future__ import annotations

import json
import shlex
import shutil
import sys
from pathlib import Path

import pytest
import yaml
from click.testing import CliRunner, Result

from devops_control_plane import __version__
from devops_control_plane.core.services.pages_builders import PipelineResult
from devops_control_plane.core.services.pages_builders.docusaurus import DocusaurusBuilder
from devops_control_plane.main import cli


@pytest.fixture
def project(tmp_path: Path) -> Path:
    (tmp_path / "project.yml").write_text("version: 1\nname: demo\n", encoding="utf-8")
    site = tmp_path / "site"
    site.mkdir()
    (site / "index.html").write_text("<h1>hello</h1>", encoding="utf-8")
    return tmp_path


def _pages(project: Path, *args: str) -> Result:
    return CliRunner().invoke(
        cli, ["--config", str(project / "project.yml"), "pages", *args],
    )


def _json(result: Result) -> object:
    start = min(i for i in (result.output.find("{"), result.output.find("[")) if i >= 0)
    return json.loads(result.output[start:])


def test_add_then_list(project: Path) -> None:
    added = _pages(project, "add", "docs", "-b", "raw", "-s", "site")
    assert added.exit_code == 0, added.output

    listed = _pages(project, "list")
    assert "docs [raw] → site" in listed.output
    assert _json(_pages(project, "list", "--json")) == [{
        "name": "docs", "source": "site", "builder": "raw",
        "path": "/docs", "auto": False, "config": {},
    }]


def test_add_rejects_duplicate(project: Path) -> None:
    _pages(project, "add", "docs", "-b", "raw", "-s", "site")
    again = _pages(project, "add", "docs", "-b", "raw", "-s", "site")
    assert again.exit_code == 1


def test_output_option_reaches_the_custom_builder_only(project: Path) -> None:
    ok = _pages(project, "add", "app", "-b", "custom", "-s", "site", "-o", "dist", "--json")
    assert _json(ok)["config"] == {"output_dir": "dist"}

    refused = _pages(project, "add", "docs", "-b", "raw", "-s", "site", "-o", "dist")
    assert refused.exit_code == 2
    assert "only supported by the 'custom' builder" in refused.output


def test_status_build_and_merge(project: Path) -> None:
    _pages(project, "add", "docs", "-b", "raw", "-s", "site")
    assert "docs: pending" in _pages(project, "status").output
    assert _pages(project, "merge").exit_code == 1

    built = _pages(project, "build", "docs")
    assert built.exit_code == 0, built.output
    assert "Build succeeded" in built.output

    status = _json(_pages(project, "status", "--json"))
    assert status["docs"]["state"] == "built"

    merged = _pages(project, "merge")
    assert merged.exit_code == 0, merged.output
    assert (project / ".pages/_merged/docs/index.html").is_file()


def test_build_of_unknown_segment_fails(project: Path) -> None:
    result = _pages(project, "build", "nope")
    assert result.exit_code == 1
    assert "Error:" in result.output


@pytest.mark.parametrize(
    ("outcome", "exit_code", "text"),
    [
        ({"ok": True, "output": "pushed"}, 0, "Deployed"),
        ({"ok": False, "error": "no remote"}, 1, "no remote"),
    ],
)
def test_deploy_reports_the_engine_result(
    project: Path, monkeypatch: pytest.MonkeyPatch,
    outcome: dict, exit_code: int, text: str,
) -> None:
    monkeypatch.setattr("devops_control_plane.core.services.pages_engine.deploy_to_ghpages", lambda _root: outcome)
    result = _pages(project, "deploy")
    assert result.exit_code == exit_code
    assert text in result.output


def test_ci_without_segments_is_an_error(project: Path) -> None:
    result = _pages(project, "ci")
    assert result.exit_code == 1
    assert "No segments configured" in result.output


def test_build_for_a_published_site(project: Path, monkeypatch) -> None:
    """Each builder is told the address of its segment, and of the others."""
    seen = {}

    def run(builder, segment, workspace):
        seen[segment.name] = segment.config
        return PipelineResult(ok=True, segment=segment.name, builder="raw")

    monkeypatch.setattr("devops_control_plane.core.services.pages.engine.run_pipeline", run)
    (project / "project.yml").write_text(yaml.safe_dump({"name": "demo", "pages": {
        "root_segment": "home",
        "segments": [
            {"name": "home", "source": "site", "builder": "raw", "path": "/home"},
            {"name": "docs", "source": "site", "builder": "raw", "path": "/guides"},
            {"name": "blog", "source": "site", "builder": "raw", "path": "/blog",
             "config": {"base_url": "/chosen/"}},
        ],
    }}), encoding="utf-8")

    for name in ("home", "docs", "blog"):
        assert _pages(project, "build", name, "--base-url", "/my-repo").exit_code == 0
    assert seen["home"]["base_url"] == "/my-repo/"
    assert seen["docs"]["base_url"] == "/my-repo/guides/"
    assert seen["blog"]["base_url"] == "/chosen/"
    assert seen["docs"]["segment_urls"] == {
        "home": "/my-repo/", "docs": "/my-repo/guides/", "blog": "/my-repo/blog/",
    }

    # At the top of a domain, GitHub gives an empty path
    _pages(project, "build", "docs", "--base-url", "")
    assert seen["docs"]["base_url"] == "/guides/"

    # The dashboard's preview has its own address
    _pages(project, "build", "docs")
    assert "base_url" not in seen["docs"]


def test_build_accepts_a_smart_folder(project: Path, monkeypatch) -> None:
    monkeypatch.setattr(
        "devops_control_plane.core.services.pages.engine.run_pipeline",
        lambda builder, segment, workspace: PipelineResult(ok=True, segment=segment.name, builder="raw"),
    )
    (project / "project.yml").write_text(yaml.safe_dump({
        "name": "demo",
        "smart_folders": [{"name": "code-docs", "target": "code-docs", "sources": []}],
        "pages": {"segments": [
            {"name": "code", "source": "code-docs", "builder": "raw", "path": "/code"},
            {"name": "gone", "source": "missing", "builder": "raw", "path": "/gone"},
        ]},
    }), encoding="utf-8")

    assert _pages(project, "build", "code").exit_code == 0
    missing = _pages(project, "build", "gone")
    assert missing.exit_code == 1
    assert "Source folder not found: missing" in missing.output


def _workflow_commands(workflow: dict) -> list[str]:
    return [line for step in workflow["jobs"]["build"]["steps"]
            for line in step.get("run", "").splitlines()]


def test_the_workflow_builds_from_a_fresh_checkout(project: Path) -> None:
    """Run the generated commands where .pages/ doesn't exist."""
    _pages(project, "add", "my docs", "-b", "raw", "-s", "site")
    assert _pages(project, "ci").exit_code == 0

    workflow = yaml.safe_load(
        (project / ".github/workflows/deploy-pages.yml").read_text(encoding="utf-8"),
    )
    assert not (project / ".pages").exists()
    install, *commands = _workflow_commands(workflow)
    assert install == f"pip install devops-control-plane=={__version__}"
    for command in commands:
        program, _, *args = shlex.split(command.replace("$BASE_URL", "/my-repo"))
        assert program == "controlplane"
        result = _pages(project, *args)
        assert result.exit_code == 0, result.output

    uploaded = next(step["with"]["path"] for step in workflow["jobs"]["build"]["steps"]
                    if "upload-pages-artifact" in step.get("uses", ""))
    assert (project / uploaded / "my docs/index.html").is_file()


@pytest.mark.parametrize(("builder", "package", "action"), [
    ("mkdocs", "mkdocs-material", None),
    ("sphinx", "myst-parser", None),
    ("docusaurus", None, "actions/setup-node"),
    ("hugo", None, "peaceiris/actions-hugo"),
])
def test_the_workflow_installs_the_builder(
    project: Path, builder: str, package: str | None, action: str | None,
) -> None:
    _pages(project, "add", "docs", "-b", builder, "-s", "site")
    _pages(project, "ci")
    text = (project / ".github/workflows/deploy-pages.yml").read_text(encoding="utf-8")

    assert (package or action or "") in text
    assert "uses" in yaml.safe_load(text)["jobs"]["build"]["steps"][0]


def test_this_project_uses_the_generated_workflow(tmp_path: Path) -> None:
    """Except that it installs itself from the checkout."""
    root = Path(__file__).parent.parent
    shutil.copy(root / "project.yml", tmp_path)
    assert _pages(tmp_path, "ci").exit_code == 0

    path = ".github/workflows/deploy-pages.yml"
    generated = (tmp_path / path).read_text(encoding="utf-8")
    assert (root / path).read_text(encoding="utf-8") == generated.replace(
        f"pip install devops-control-plane=={__version__}", "pip install .",
    )


def test_docusaurus_doesnt_need_the_web_extra(monkeypatch) -> None:
    monkeypatch.setitem(sys.modules, "flask", None)
    monkeypatch.setattr(DocusaurusBuilder, "_admin_url_cache", None)
    assert DocusaurusBuilder._admin_url() == "http://localhost:8000"
