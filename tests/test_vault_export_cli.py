"""`vault export` must leave a file that can be opened again."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from click.testing import CliRunner

from devops_control_plane.core.services.vault import import_vault_file, lock_vault
from devops_control_plane.main import cli

PASSWORD = "export-password"


@pytest.fixture()
def project(tmp_path: Path) -> Path:
    (tmp_path / "project.yml").write_text("name: shop\n")
    (tmp_path / ".env").write_text("A=dev\n")
    return tmp_path


def _export(root: Path, *args: str, stdin: str | None = None):
    config = ["--config", str(root / "project.yml")]
    return CliRunner().invoke(cli, [*config, "vault", "export", *args], input=stdin)


def _restored(envelope: str, root: Path) -> str:
    target = root / "restored"
    import_vault_file(json.loads(envelope), target, PASSWORD)
    return target.read_text()


def test_saves_a_file_that_can_be_restored(project: Path) -> None:
    result = _export(project, str(project / ".env"), "-p", PASSWORD)

    assert result.exit_code == 0, result.output
    assert ".env.export.json" in result.output
    assert _restored((project / ".env.export.json").read_text(), project) == "A=dev\n"


def test_output_option(project: Path) -> None:
    out = project / "backup.json"
    result = _export(project, str(project / ".env"), "-p", PASSWORD, "-o", str(out))

    assert result.exit_code == 0, result.output
    assert _restored(out.read_text(), project) == "A=dev\n"


def test_never_replaces_an_earlier_export(project: Path) -> None:
    (project / ".env.export.json").write_text("earlier")
    result = _export(project, str(project / ".env"), "-p", PASSWORD)

    assert result.exit_code == 1
    assert "--output" in result.output
    assert (project / ".env.export.json").read_text() == "earlier"


def test_json_can_be_redirected(project: Path) -> None:
    """The questions go to stderr, or they would end up in the file."""
    result = _export(project, str(project / ".env"), "--json", stdin=f"{PASSWORD}\n{PASSWORD}\n")

    assert result.exit_code == 0, result.output
    assert _restored(result.stdout, project) == "A=dev\n"
    assert not (project / ".env.export.json").exists()


def test_a_typo_in_the_password_is_noticed(project: Path) -> None:
    result = _export(project, str(project / ".env"), stdin=f"{PASSWORD}\nother-password\n")

    assert result.exit_code != 0
    assert not (project / ".env.export.json").exists()


@pytest.mark.parametrize("name", [".env", ".env.vault"])
def test_locked_file(project: Path, name: str) -> None:
    lock_vault(project / ".env", PASSWORD)
    result = _export(project, str(project / name), "-p", PASSWORD)

    assert result.exit_code == 1
    assert "locked" in result.output
    assert not list(project.glob("*.export.json"))


def test_short_password(project: Path) -> None:
    result = _export(project, str(project / ".env"), "-p", "short")

    assert result.exit_code == 1
    assert "at least 8 characters" in result.output
