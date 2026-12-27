"""Artifacts: from the command line, and what publishing got wrong."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest
import yaml
from click.testing import CliRunner, Result

from devops_control_plane.core.services.artifacts import engine
from devops_control_plane.core.services.artifacts.builders import list_builders
from devops_control_plane.core.services.artifacts.engine import ArtifactTarget
from devops_control_plane.main import cli
from devops_control_plane.ui.cli.artifacts import BUILDERS
from devops_control_plane.ui.web.server import create_app

PROJECT = """\
# our shop
name: shop
modules:
  - name: app   # the app
    path: .
    stack: python
"""
TOKENS = (
    "PYPI_TOKEN", "TEST_PYPI_TOKEN", "NPM_TOKEN", "CARGO_REGISTRY_TOKEN", "CRATES_TOKEN", "CARGO_HOME",
    "GEM_HOST_API_KEY", "XDG_DATA_HOME",
)


@pytest.fixture()
def root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = tmp_path / "shop"
    (root / "bin").mkdir(parents=True)
    (root / "project.yml").write_text(PROJECT)
    (root / "pyproject.toml").write_text('[project]\nname = "shop"\nversion = "1.2.0"\n[build-system]\n')
    monkeypatch.setenv("PATH", f"{root / 'bin'}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("HOME", str(tmp_path))
    for name in TOKENS:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.chdir(root)
    return root


def _program(root: Path, name: str, script: str) -> None:
    path = root / "bin" / name
    path.write_text(f"#!/bin/sh\n{script}\n")
    path.chmod(0o755)


def _cli(*args: str, answer: str = "") -> Result:
    return CliRunner().invoke(cli, ["artifacts", *args], input=answer)


def _add_bundle(command: str = "mkdir -p dist; echo x > dist/shop-1.2.0.whl") -> None:
    result = _cli("add", "bundle", "--builder", "script", "--command", command)
    assert result.exit_code == 0, result.output


def test_add_build_and_remove(root: Path) -> None:
    _add_bundle()
    assert "not built" in _cli("list").output
    result = _cli("build")
    assert result.exit_code == 0 and "✅ Built" in result.output
    assert "built 2" in _cli("list").output
    assert (root / ".artifacts" / "bundle").is_dir()
    assert (root / ".artifacts" / ".gitignore").read_text() == "*\n"

    assert _cli("remove", "bundle").exit_code == 0
    assert (root / "dist" / "shop-1.2.0.whl").exists()
    assert not (root / ".artifacts" / "bundle").exists()
    text = (root / "project.yml").read_text()
    assert text.startswith(PROJECT), "comments and layout stay"
    assert yaml.safe_load(text)["artifacts"] == {"targets": []}
    _add_bundle()  # after an empty list


def test_a_detected_target_needs_only_its_name(root: Path) -> None:
    assert "pip-package" in _cli("detect").output
    assert _cli("add", "pip-package").exit_code == 0
    assert engine.get_targets(root)[0].builder == "pip"
    again, unknown = _cli("add", "pip-package"), _cli("add", "nothing")
    assert again.exit_code == 1 and "already exists" in again.output
    assert unknown.exit_code == 1 and "--builder" in unknown.output


def test_the_choice_of_builders_is_complete() -> None:
    assert list(BUILDERS) == list_builders()


def test_a_failed_build_is_a_failure(root: Path) -> None:
    _add_bundle("echo the-reason; exit 4")
    result = _cli("build", "bundle")
    assert result.exit_code == 1 and "the-reason" in result.output
    data = _cli("build", "--json")
    assert data.exit_code == 1 and json.loads(data.output)["results"][0]["ok"] is False
    assert _cli("build", "other").exit_code == 1


@pytest.mark.parametrize("section", [
    "artifacts:\n", "artifacts: {}\n", "artifacts:\n  targets: []\n", "artifacts:\n  note: x  # kept\n",
    "artifacts:\n  targets:\n  - name: one\n    builder: script\n",
])
def test_every_way_to_write_the_section(root: Path, section: str) -> None:
    config = root / "project.yml"
    config.write_text(f"name: shop\n{section}# the end\nweb: {{port: 9000}}\n")
    before = [t.name for t in engine.get_targets(root)]
    _add_bundle("true")
    assert [t.name for t in engine.get_targets(root)] == [*before, "bundle"]
    assert "# the end" in config.read_text()


@pytest.mark.parametrize("name", ["..", "../../x", "", "a/b", ".hidden"])
def test_a_name_cant_leave_the_workspace(root: Path, name: str) -> None:
    with pytest.raises(ValueError):
        engine.add_target(root, ArtifactTarget(name=name))
    # Not even one written by hand
    (root / ".artifacts").mkdir()
    (root / "project.yml").write_text(
        yaml.safe_dump({"name": "shop", "artifacts": {"targets": [{"name": name}]}}),
    )
    if name:
        engine.remove_target(root, name)
    assert (root / "bin").is_dir() and (root / ".artifacts").is_dir()


def test_the_dashboard_adds_a_target_and_keeps_comments(root: Path) -> None:
    client = create_app(project_root=root, config_path=root / "project.yml").test_client()
    response = client.post("/api/artifacts/targets", json={"name": "bundle", "builder": "script"})
    assert response.status_code == 200
    assert (root / "project.yml").read_text().startswith(PROJECT)
    assert client.post("/api/artifacts/targets", json={"name": "../x"}).status_code == 409


def test_pypi_token_from_env_file_isnt_an_argument(root: Path) -> None:
    _add_bundle()
    _cli("build")
    (root / "dist" / "shop-1.1.0.whl").write_text("old")
    assert "Missing: " in _cli("publish", "bundle", "--to", "pypi").output

    (root / ".env").write_text("PYPI_TOKEN='tok-123'  # mine\n")
    _program(root, "twine", 'echo "$TWINE_PASSWORD" > ../used; echo "$*" > ../args; echo "$TWINE_PASSWORD"'
             .replace("../", f"{root}/"))
    refused = _cli("publish", "bundle", "--to", "pypi", "--file", "shop-1.2.0.whl", answer="n\n")
    assert refused.exit_code == 1 and not (root / "used").exists()
    result = _cli("publish", "bundle", "--to", "pypi", "--file", "shop-1.2.0.whl", answer="y\n")
    assert result.exit_code == 0, result.output
    assert (root / "used").read_text() == "tok-123\n"
    arguments = (root / "args").read_text()
    assert "tok-123" not in arguments and "tok-123" not in result.output
    assert "shop-1.2.0.whl" in arguments and "1.1.0" not in arguments


def test_a_partly_failed_release_is_a_failure(root: Path) -> None:
    _add_bundle("mkdir -p dist; echo x > dist/a.whl; echo x > dist/b.whl")
    _cli("build")
    _program(root, "gh", """case "$*" in
  "release upload"*b.whl*) echo refused >&2; exit 1;;
  "release view"*) exit 1;;
  "release create"*) echo https://example.test/release;;
esac""")
    _program(root, "git", "exit 0")
    result = _cli("publish", "bundle", "--to", "github-release", "--yes")
    assert result.exit_code == 1 and "missing: b.whl" in result.output


def test_destinations_without_a_publisher_arent_offered(root: Path) -> None:
    _program(root, "docker", "exit 0")
    _add_bundle()
    assert "✗ dockerhub  — Not supported yet" in _cli("publish", "bundle").output


def _crate(root: Path, more: str = "") -> None:
    (root / "project.yml").write_text(PROJECT.replace("stack: python", "stack: rust"))
    (root / "pyproject.toml").unlink()
    (root / "Cargo.toml").write_text(f'[package]\nname = "shop"\nversion = "1.2.0"\n{more}')
    _program(root, "cargo", 'echo "$* token=$CARGO_REGISTRY_TOKEN"; exit $(cat fail 2>/dev/null || echo 0)')


def test_publish_a_crate(root: Path) -> None:
    _crate(root)
    _add_bundle()
    _cli("build")
    assert "✗ crates-io  — Missing: CARGO_REGISTRY_TOKEN" in _cli("publish", "bundle").output

    (root / ".env").write_text("CARGO_REGISTRY_TOKEN=secret  # ours\n")
    result = _cli("publish", "bundle", "--to", "crates-io", "--yes")
    assert result.exit_code == 0, result.output
    assert "publish token=secret" in result.output
    assert "https://crates.io/crates/shop/1.2.0" in result.output
    assert "shop-1.2.0.whl" not in result.output, "cargo packs the sources"

    (root / "fail").write_text("101")
    result = _cli("publish", "bundle", "--to", "crates-io", "--yes")
    assert result.exit_code == 1 and "cargo publish failed for shop 1.2.0" in result.output


def test_a_private_crate_isnt_published(root: Path) -> None:
    _crate(root, "publish = false\n")
    (Path.home() / ".cargo").mkdir(exist_ok=True)
    (Path.home() / ".cargo" / "credentials.toml").write_text("")  # signed in: no token needed
    _add_bundle()
    _cli("build")
    result = _cli("publish", "bundle", "--to", "crates-io", "--yes")
    assert result.exit_code == 1 and "publish = false" in result.output
    assert "token=" not in result.output


def test_publish_the_gems_of_the_version(root: Path) -> None:
    (root / "project.yml").write_text(PROJECT.replace("stack: python", "stack: ruby"))
    (root / "pyproject.toml").unlink()
    (root / "Gemfile").touch()
    (root / "shop.gemspec").touch()
    (root / ".env").write_text("GEM_HOST_API_KEY=secret\n")
    _program(root, "gem", 'echo "$1 $(basename "$2") key=$GEM_HOST_API_KEY"')
    _add_bundle("mkdir -p dist; cd dist; touch shop-1.1.0.gem shop-1.2.0.gem shop-1.2.0-x86_64-linux.gem notes.txt")
    _cli("build")
    result = _cli("publish", "bundle", "--to", "rubygems", "--version", "1.2.0", "--yes")
    assert result.exit_code == 0, result.output
    assert "push shop-1.2.0.gem key=secret" in result.output
    assert "push shop-1.2.0-x86_64-linux.gem key=secret" in result.output
    assert "1.1.0" not in result.output and "notes.txt" not in result.output

    # An older one, when asked for
    result = _cli("publish", "bundle", "--to", "rubygems", "--file", "shop-1.1.0.gem", "--yes")
    assert result.exit_code == 0 and "push shop-1.1.0.gem" in result.output

    result = _cli("publish", "bundle", "--to", "rubygems", "--version", "9.0.0", "--yes")
    assert result.exit_code == 1 and "push" not in result.output
