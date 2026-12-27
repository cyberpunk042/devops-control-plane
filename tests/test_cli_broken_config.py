"""A problem in project.yml is a message, not a traceback."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from click.testing import CliRunner

from devops_control_plane.core.config.loader import load_project
from devops_control_plane.main import cli

COMMANDS = ["artifacts list", "ci coverage", "pages list", "quality status", "scripts list", "artifacts detect"]


@pytest.mark.parametrize("command", COMMANDS)
@pytest.mark.parametrize("as_json", [False, True])
def test_invalid_yaml(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, command: str, as_json: bool) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / "project.yml").write_text("name: [shop\n", encoding="utf-8")
    result = CliRunner().invoke(cli, [*command.split(), *(["--json"] if as_json else [])])
    assert result.exit_code == 1
    assert isinstance(result.exception, SystemExit)
    if as_json:
        assert "Invalid YAML" in json.loads(result.stdout)["error"]
    else:
        assert "❌ Invalid YAML" in result.output


@pytest.mark.parametrize("command", ["build docs", "merge", "deploy", "ci"])
def test_pages_in_json(tmp_path: Path, command: str) -> None:
    (tmp_path / "project.yml").write_text("name: [shop\n", encoding="utf-8")
    config = ["--config", str(tmp_path / "project.yml")]
    result = CliRunner().invoke(cli, [*config, "pages", *command.split(), "--json"])
    assert result.exit_code == 1
    assert json.loads(result.stdout)["error"]


def test_keys_with_nothing_after_them(tmp_path: Path) -> None:
    path = tmp_path / "project.yml"
    path.write_text("name: shop\ndescription:\nmodules:\nenvironments:\nweb:\n", encoding="utf-8")
    project = load_project(path)
    assert (project.modules, project.environments, project.description) == ([], [], "")


def test_unknown_things_in_json(tmp_path: Path) -> None:
    (tmp_path / "project.yml").write_text("name: shop\n", encoding="utf-8")
    config = ["--config", str(tmp_path / "project.yml")]
    for command in (["scripts", "info", "nope"], ["content", "inspect", str(tmp_path / "project.yml")]):
        result = CliRunner().invoke(cli, [*config, *command, "--json"])
        assert result.exit_code == 1
        assert json.loads(result.stdout)["error"]
