"""controlplane config module/env — change project.yml without spoiling it."""

from __future__ import annotations

import difflib
import json
from pathlib import Path

import pytest
from click.testing import CliRunner, Result

from devops_control_plane.core.config.loader import load_project
from devops_control_plane.main import cli

COMMENTED = """\
# Our shop
name: shop   # short name

modules:
  # The one that earns the money
  - name: api
    path: api
    description: >
      Orders and
      catalogue

  - name: web      # storefront
    path: "web"

# ── Where it runs ──
environments:
  - {name: dev, default: true}
  - name: prod

content_folders: [docs]
"""


@pytest.fixture()
def root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    for folder in ("api", "web", "jobs"):
        (tmp_path / folder).mkdir()
    (tmp_path / "jobs" / "go.mod").write_text("module jobs\n\ngo 1.22\n")
    (tmp_path / "project.yml").write_text(COMMENTED)
    monkeypatch.chdir(tmp_path)
    return tmp_path


def _config(*args: str) -> Result:
    return CliRunner().invoke(cli, ["config", *args])


def _changes(root: Path) -> list[str]:
    lines = difflib.ndiff(COMMENTED.splitlines(), (root / "project.yml").read_text().splitlines())
    return [line for line in lines if line[0] in "+-"]


def test_adding_a_module_only_adds_its_lines(root: Path) -> None:
    result = _config("module", "add", "jobs", "--description", "Night: jobs")
    assert result.exit_code == 0, result.output
    assert _changes(root) == [
        "+   - name: jobs",
        "+     path: jobs",
        "+     domain: service",
        "+     stack: go",
        "+     description: 'Night: jobs'",
    ]
    assert [m.name for m in load_project().modules] == ["api", "web", "jobs"]


def test_the_folder_is_relative_to_where_you_are(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(root / "jobs")
    assert _config("module", "add", ".").exit_code == 0
    assert load_project().modules[-1].path == "jobs"


@pytest.mark.parametrize(("name", "lines"), [
    ("api", 6), ("web", 2),
])
def test_removing_a_module_keeps_the_rest(root: Path, name: str, lines: int) -> None:
    assert _config("module", "remove", name).exit_code == 0
    changes = _changes(root)
    assert len(changes) in (lines, lines - 1) and all(c.startswith("-") for c in changes), changes
    assert "# ── Where it runs ──" in (root / "project.yml").read_text()
    assert len(load_project().modules) == 1
    assert (root / name).is_dir()


def test_the_last_module_can_go_and_come_back(root: Path) -> None:
    for name in ("api", "web"):
        assert _config("module", "remove", name).exit_code == 0
    assert load_project().modules == []
    assert _config("module", "add", "web").exit_code == 0
    assert [m.name for m in load_project().modules] == ["web"]
    assert "# ── Where it runs ──" in (root / "project.yml").read_text()


@pytest.mark.parametrize("text", [
    "name: x\n",
    "name: x",
    "name: x\nmodules: []  # none yet\nversion: 1\n",
    "name: x\nmodules:\n- name: a\n  path: a\nversion: 1\n",
    "name: x\nmodules: [{name: a, path: a}]\nversion: 1\n",
    "name: x\nmodules: [\n  {name: a, path: a},\n  {name: b, path: b}\n]\n",
    "name: x\nmodules:\n- {name: a, path: .}\n- {name: b, path: b}",
    "name: x\r\nmodules:\r\n  - name: a\r\n    path: a\r\nversion: 1\r\n",
    "modules:\n  - name: a\n    path: a\n    description: |\n      two\n      lines\n\n\nname: x\n",
])
def test_every_way_to_write_the_list(root: Path, text: str) -> None:
    file = root / "project.yml"
    file.write_bytes(text.encode())
    before = [m.name for m in load_project().modules]
    assert _config("module", "add", "jobs").exit_code == 0
    assert [m.name for m in load_project().modules] == [*before, "jobs"]
    if "\r\n" in text:
        assert file.read_bytes().count(b"\n") == file.read_bytes().count(b"\r\n")
    for name in [*before, "jobs"]:
        result = _config("module", "remove", name)
        assert result.exit_code == 0, result.output
    assert load_project().modules == []


def test_a_file_it_cannot_change_safely_stays_as_it_is(root: Path) -> None:
    text = "name: x\nbase: &m [{name: a, path: a}]\nmodules: *m\n"
    (root / "project.yml").write_text(text)
    result = _config("module", "add", "jobs")
    assert result.exit_code == 1 and "by hand" in result.output
    assert (root / "project.yml").read_text() == text


@pytest.mark.parametrize(("args", "message"), [
    (("module", "add", "nope"), "Not a folder"),
    (("module", "add", ".."), "outside the project"),
    (("module", "add", "api"), "already the module 'api'"),
    (("module", "add", "jobs", "--name", "web"), "already a module"),
    (("module", "add", "jobs", "--stack", "cobol"), "Unknown stack"),
    (("module", "remove", "nope"), "In project.yml: api, web"),
    (("env", "add", "dev"), "already an environment"),
    (("env", "add", "../x"), "Invalid name"),
    (("env", "add", "active"), "another use"),
    (("env", "remove", "nope"), "In project.yml: dev, prod"),
])
def test_mistakes_are_explained_and_change_nothing(
    root: Path, args: tuple[str, ...], message: str,
) -> None:
    result = _config(*args)
    assert result.exit_code == 1 and message in result.output
    assert "error" in json.loads(_config(*args, "--json").output)
    assert _changes(root) == []


def test_a_new_default_environment_replaces_the_old_one(root: Path) -> None:
    assert _config("env", "add", "staging", "--default").exit_code == 0
    assert [(e.name, e.default) for e in load_project().environments] == [
        ("dev", False), ("prod", False), ("staging", True),
    ]
    assert "{name: dev, default: false}" in (root / "project.yml").read_text()


def test_removing_an_environment_keeps_its_files_and_refuses_the_active_one(root: Path) -> None:
    (root / ".env.prod").write_text("A=1\n")
    result = _config("env", "remove", "prod")
    assert result.exit_code == 0 and ".env.prod" in result.output
    assert (root / ".env.prod").exists()

    assert _config("env", "add", "prod").exit_code == 0
    (root / ".env.active").write_text("dev")
    assert "is active" in _config("env", "remove", "dev").output


def test_without_a_project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    result = _config("env", "add", "dev")
    assert result.exit_code == 1 and "controlplane init" in result.output
