"""Tests for the ``controlplane pages`` commands against the real engine."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from click.testing import CliRunner, Result

from src.main import cli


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
    assert _json(ok)["config"] == {"output_dir": "dist"}  # type: ignore[index]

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
    assert status["docs"]["state"] == "built"  # type: ignore[index]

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
    monkeypatch.setattr("src.core.services.pages_engine.deploy_to_ghpages", lambda _root: outcome)
    result = _pages(project, "deploy")
    assert result.exit_code == exit_code
    assert text in result.output


def test_ci_without_segments_is_an_error(project: Path) -> None:
    result = _pages(project, "ci")
    assert result.exit_code == 1
    assert "No segments configured" in result.output
