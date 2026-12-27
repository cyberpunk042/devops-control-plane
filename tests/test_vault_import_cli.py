"""`vault import` restores a copy, and never replaces a file unasked."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from click.testing import CliRunner, Result

from devops_control_plane.core.services.vault import lock_vault
from devops_control_plane.main import cli

PASSWORD = "export-password"


@pytest.fixture()
def project(tmp_path: Path, monkeypatch) -> Path:
    monkeypatch.chdir(tmp_path)
    (tmp_path / "project.yml").write_text("name: shop\n")
    (tmp_path / ".env").write_text("A=1\nB=2\n")
    assert _vault("export", ".env", "-p", PASSWORD).exit_code == 0
    return tmp_path


def _vault(*args: str, stdin: str | None = None) -> Result:
    return CliRunner().invoke(cli, ["vault", *args], input=stdin)


def _import(*args: str, stdin: str | None = None, password: str = PASSWORD) -> Result:
    return _vault("import", ".env.export.json", "-p", password, *args, stdin=stdin)


def test_restores_under_the_original_name(project: Path) -> None:
    (project / ".env").unlink()
    result = _vault("import", ".env.export.json", stdin=f"{PASSWORD}\n")
    assert result.exit_code == 0, result.output
    assert (project / ".env").read_text() == "A=1\nB=2\n"


@pytest.mark.parametrize(("args", "stdin", "replaced"), [
    ([], "y\n", True), ([], "n\n", False), (["--force"], None, True), (["--dry-run"], None, False),
])
def test_existing_file(project: Path, args: list[str], stdin: str | None, replaced: bool) -> None:
    (project / ".env").write_text("A=9\nC=3\n")
    result = _import(*args, stdin=stdin)
    assert [line.split() for line in result.stdout.splitlines()[:3]] == [
        ["changed", "A"], ["added", "B"], ["removed", "C"],
    ]
    assert (project / ".env").read_text() == ("A=1\nB=2\n" if replaced else "A=9\nC=3\n")


def test_files_that_are_not_text(project: Path) -> None:
    content = bytes(range(256))
    (project / "key.p12").write_bytes(content)
    assert _vault("export", "key.p12", "-p", PASSWORD).exit_code == 0
    result = _vault("import", "key.p12.export.json", "-p", PASSWORD, "-o", "back.p12")
    assert result.exit_code == 0, result.output
    assert (project / "back.p12").read_bytes() == content


def test_wrong_password(project: Path) -> None:
    result = _import("--force", password="not-the-password")
    assert result.exit_code == 1
    assert "Wrong password" in result.stderr


def test_locked_file_is_left_alone(project: Path) -> None:
    lock_vault(project / ".env", "passphrase")
    result = _import("--force")
    assert result.exit_code == 1
    assert "locked" in result.stderr
    assert not (project / ".env").exists()


@pytest.mark.parametrize("content", ["", "[]", "{}", "not json"])
def test_other_files(project: Path, content: str) -> None:
    (project / ".env.export.json").write_text(content)
    result = _import("--force")
    assert result.exit_code == 1
    assert "isn't a copy" in result.stderr


def test_the_copy_cant_choose_another_folder(project: Path) -> None:
    copy = project / ".env.export.json"
    envelope = json.loads(copy.read_text()) | {"original_name": "../../outside.txt"}
    copy.write_text(json.dumps(envelope))
    assert _import().exit_code == 0
    assert (project / "outside.txt").read_text() == "A=1\nB=2\n"
