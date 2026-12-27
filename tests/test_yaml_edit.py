"""Saving to project.yml from the dashboard keeps what people wrote in it."""

from __future__ import annotations

import copy
import difflib
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
import yaml

from devops_control_plane.core.services import config_ops
from devops_control_plane.core.services.k8s.wizard import save_wizard_state, wipe_wizard_state
from devops_control_plane.core.services.pages import engine as pages
from devops_control_plane.core.services.yaml_edit import edit_yaml, save_yaml
from devops_control_plane.ui.web.server import create_app

TEXT = """\
# Our shop
name: shop   # short name
empty:
notes: |
  one
  two

modules:   # what we run
  # The one that earns the money
  - name: api
    path: api      # where
    description: >
      Orders and
      catalogue

  - name: web      # storefront
    path: "web"
    version_plan: {target: '3.12'}

# -- Where it runs --
environments:
- name: dev
- name: prod
# the end
"""


def _changes(before: str, after: str) -> list[str]:
    return [line for line in difflib.ndiff(before.splitlines(), after.splitlines()) if line[0] in "+-"]


def _set(path: str, value: Any) -> Callable[[dict], None]:
    def change(data: Any) -> None:
        *parents, last = [int(p) if p.isdigit() else p for p in path.split("/")]
        for parent in parents:
            data = data[parent]
        if value is ...:
            del data[last]
        elif isinstance(last, int) and last >= len(data):
            data.append(value)
        else:
            data[last] = value
    return change


@pytest.mark.parametrize(("change", "expected"), [
    (_set("name", "store"), ["- name: shop   # short name", "+ name: store   # short name"]),
    (_set("empty", 3), ["- empty:", "+ empty: 3"]),
    (_set("notes", ...), ["- notes: |", "-   one", "-   two"]),
    (_set("notes", "a: b"), ["+ notes: 'a: b'", "- notes: |", "-   one", "-   two"]),
    (_set("modules/1/path", "site"), ['-     path: "web"', '+     path: "site"']),
    (_set("modules/0/stack", "go"), ["+     stack: go"]),
    (_set("modules/0/description", "Orders"),
     ["-     description: >", "+     description: Orders", "-       Orders and", "-       catalogue"]),
    (_set("modules/0/path", ...), ["-     path: api      # where"]),
    (_set("modules/1/version_plan", {"target": "3.13", "steps": [{"id": "a", "done": True}]}),
     ["-     version_plan: {target: '3.12'}", "+     version_plan: {target: '3.13', steps: [{id: a, done: true}]}"]),
    (_set("environments/2", {"name": "test"}), ["+ - name: test"]),
    (_set("environments/0", ...), ["- - name: dev"]),
    (_set("environments", ...), ["- environments:", "- - name: dev", "- - name: prod"]),
    (_set("web", {"port": 8001}), ["+ web:", "+   port: 8001"]),
])
def test_only_what_changed_is_written(change: Callable[[dict], None], expected: list[str]) -> None:
    data = yaml.safe_load(TEXT)
    change(data)
    after = edit_yaml(TEXT, data)
    assert after is not None
    assert yaml.safe_load(after) == data
    assert _changes(TEXT, after) == expected


def test_several_changes_at_the_same_place() -> None:
    data = yaml.safe_load(TEXT)
    data["environments"][1]["default"] = True
    data["environments"].append({"name": "test"})
    data["web"] = {"port": 1}
    del data["name"]
    after = edit_yaml(TEXT, data)
    assert after and yaml.safe_load(after) == data
    assert _changes(TEXT, after) == [
        "- name: shop   # short name", "+   default: true", "+ - name: test", "+ web:", "+   port: 1",
    ]
    # The last key goes, and another one comes
    after = edit_yaml("a: 1  # one\nb: 2\n", {"a": 1, "c": 3})
    assert after == "a: 1  # one\nc: 3\n"


def test_true_and_1_are_not_the_same() -> None:
    assert edit_yaml("a: 1\n", {"a": True}) == "a: true\n"
    assert edit_yaml("a: '1'\n", {"a": 1}) == "a: 1\n"


@pytest.mark.parametrize("text", [
    "a: &x [1, 2]\nb: *x\n", "a: &x {k: 1}\nb:\n  <<: *x\n  c: 2\n", "{a: 1, b: 2}\n",
])
def test_what_cant_be_edited_is_written_again(tmp_path: Path, text: str) -> None:
    path = tmp_path / "project.yml"
    path.write_text(f"# ours\n\n{text}")
    data = copy.deepcopy(yaml.safe_load(text))
    data["b"] = {"new": [1]}
    save_yaml(path, data)
    assert yaml.safe_load(path.read_text()) == data
    assert path.read_text().startswith("# ours\n")


def test_file_details_stay(tmp_path: Path) -> None:
    path = tmp_path / "project.yml"
    path.write_bytes(TEXT.replace("\n", "\r\n").encode())
    path.chmod(0o640)
    save_yaml(path, {**yaml.safe_load(TEXT), "name": "café"})
    assert path.read_bytes().decode() == TEXT.replace("name: shop", "name: café").replace("\n", "\r\n")
    assert path.stat().st_mode & 0o777 == 0o640
    # A file that isn't valid is left alone
    path.write_text("a: [1\n")
    with pytest.raises(yaml.YAMLError):
        save_yaml(path, {"a": 1})
    assert path.read_text() == "a: [1\n"


# ── Those who write project.yml ─────────────────────────────────────


@pytest.fixture()
def root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    for folder in ("api", "web", "docs"):
        (tmp_path / folder).mkdir()
    (tmp_path / "project.yml").write_text(TEXT)
    monkeypatch.chdir(tmp_path)
    return tmp_path


def _comments(root: Path) -> list[str]:
    return [line for line in TEXT.splitlines() if "#" in line
            and line not in (root / "project.yml").read_text().splitlines()]


def test_dashboard_saves_keep_comments(root: Path) -> None:
    client = create_app(project_root=root, config_path=root / "project.yml").test_client()
    path = root / "project.yml"

    # The wizard, saved without a change
    config = client.get("/api/config").get_json()["config"]
    assert client.post("/api/config", json={"config": config}).status_code == 200
    assert path.read_text() == TEXT

    config["modules"][1]["description"] = "Shop window"
    assert client.post("/api/config", json={"config": config}).status_code == 200
    assert _changes(TEXT, path.read_text()) == ["+     description: Shop window"]
    path.write_text(TEXT)

    assert "error" not in save_wizard_state(root, {"_services": [{"name": "api"}]})
    assert not _comments(root) and "kubernetes" in yaml.safe_load(path.read_text())
    wipe_wizard_state(root)
    assert path.read_text() == TEXT

    pages._set_pages_config(root, {"segments": [{"name": "docs", "source": "docs"}]})
    assert _changes(TEXT, path.read_text()) == [
        "+ pages:", "+   segments:", "+     - name: docs", "+       source: docs",
    ]
    path.write_text(TEXT)

    done = client.post("/api/posture/module-defer", json={"module": "web", "until": "2030-01-01", "reason": "later"})
    assert done.status_code == 200, done.get_json()
    assert not _comments(root) and "deferral" in yaml.safe_load(path.read_text())["modules"][1]


def test_settings_under_a_project_key(root: Path) -> None:
    path = root / "project.yml"
    path.write_text("# ours\nproject:\n  name: shop  # short\n  modules: []\nweb: {port: 1}\n")
    config = config_ops.read_config(root)["config"]
    assert config_ops.save_config(root, {**config, "name": "store"})["ok"]
    assert path.read_text() == "# ours\nproject:\n  name: store  # short\nweb: {port: 1}\n"
