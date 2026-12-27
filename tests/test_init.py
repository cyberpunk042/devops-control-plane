"""controlplane init — create project.yml from the command line."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest
from click.testing import CliRunner, Result

from devops_control_plane.core.config.loader import load_project
from devops_control_plane.core.services.git import auth
from devops_control_plane.main import cli


@pytest.fixture()
def folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = tmp_path / "shop"
    (root / "services" / "api").mkdir(parents=True)
    (root / "services" / "api" / "go.mod").write_text("module api\n\ngo 1.22\n")
    monkeypatch.chdir(root)
    return root


def _init(*args: str, answers: str = "") -> Result:
    return CliRunner().invoke(cli, ["init", *args], input=answers)


def test_yes_writes_a_project_the_other_commands_accept(folder: Path) -> None:
    subprocess.run(["git", "init", "-q"], check=True)
    subprocess.run(["git", "remote", "add", "origin", "git@github.com:me/shop.git"], check=True)
    result = _init("--yes")
    assert result.exit_code == 0, result.output

    project = load_project(folder / "project.yml")
    assert (project.name, project.repository) == ("shop", "https://github.com/me/shop")
    assert [(m.name, m.path, m.stack) for m in project.modules] == [("api", "services/api", "go")]
    assert CliRunner().invoke(cli, ["config", "check"]).exit_code == 0
    assert "1/1 detected" in CliRunner().invoke(cli, ["detect"]).output


def test_it_asks_for_the_name_and_before_writing(folder: Path) -> None:
    assert _init(answers="store\nn\n").exit_code == 0
    assert not (folder / "project.yml").exists()
    assert _init(answers="store\ny\n").exit_code == 0
    assert load_project(folder / "project.yml").name == "store"


@pytest.mark.parametrize("args", [("--dry-run",), ("--dry-run", "--yes"), ("--json",)])
def test_nothing_is_written_without_agreement(folder: Path, args: tuple[str, ...]) -> None:
    result = _init(*args)
    assert result.exit_code == 0
    assert "api" in result.output
    assert {p.name for p in folder.iterdir()} == {"services"}


def test_json(folder: Path) -> None:
    data = json.loads(_init("--json", "--yes", "--name", "store").output)
    assert data["written"] and data["config"]["name"] == "store"
    assert load_project(folder / "project.yml").name == "store"


def test_an_existing_file_is_never_replaced(folder: Path) -> None:
    (folder / "project.yml").write_text("name: mine\n")
    result = _init("--yes")
    assert result.exit_code == 1 and "already exists" in result.output
    assert (folder / "project.yml").read_text() == "name: mine\n"
    assert json.loads(_init("--json", "--yes").output)["error"]


def test_a_folder_inside_another_project(folder: Path) -> None:
    parent = folder.parent / "project.yml"
    parent.write_text("name: outer\n")
    result = _init("--yes")
    assert "part of the project in" in result.output
    assert (folder / "project.yml").is_file()
    assert parent.read_text() == "name: outer\n"
    assert not (folder.parent / ".state").exists()


def test_an_empty_folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    assert "No modules found" in _init("--yes", "--name", "new").output
    assert load_project(tmp_path / "project.yml").modules == []


@pytest.mark.parametrize("command", [("status",), ("detect",), ("config", "check"), ("run", "test")])
def test_commands_point_to_init(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, command: tuple[str, ...],
) -> None:
    monkeypatch.chdir(tmp_path)
    result = CliRunner().invoke(cli, list(command))
    assert result.exit_code == 1 and "controlplane init" in result.output


@pytest.mark.parametrize(("remote", "url"), [
    ("git@github.com:me/shop.git", "https://github.com/me/shop"),
    ("ssh://git@git.example.com:2222/me/shop.git", "https://git.example.com/me/shop"),
    ("https://user:token@github.com/me/shop.git", "https://github.com/me/shop"),
    ("http://git.example.com:8080/me/shop/", "http://git.example.com:8080/me/shop"),
    ("/srv/git/shop.git", ""),
    ("../shop.git", ""),
    ("", ""),
])
def test_web_url(
    remote: str, url: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(auth, "get_remote_url", lambda _: remote)
    assert auth.get_web_url(tmp_path) == url
