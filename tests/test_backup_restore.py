"""Restoring a backup, from the command line and in the service."""

from __future__ import annotations

import json
import tarfile
from io import BytesIO
from pathlib import Path

import pytest
from click.testing import CliRunner, Result

from devops_control_plane.core.services.backup.ops import create_backup, restore_backup
from devops_control_plane.main import cli


@pytest.fixture()
def root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    (tmp_path / "project.yml").write_text("name: x\n")
    (tmp_path / ".env").write_text('CONTENT_VAULT_ENC_KEY="a-long-enough-key"\n')
    (tmp_path / "docs" / "guides").mkdir(parents=True)
    (tmp_path / "docs" / "a.md").write_text("old a")
    (tmp_path / "docs" / "guides" / "run.sh").write_text("#!/bin/sh\n")
    (tmp_path / "docs" / "guides" / "run.sh").chmod(0o755)
    monkeypatch.chdir(tmp_path)
    return tmp_path


def _backup(root: Path, **options: bool) -> str:
    return str(create_backup(root, "docs", ["docs/a.md", "docs/guides"], **options)["full_path"])


def _restore(*args: str, answer: str = "") -> Result:
    return CliRunner().invoke(cli, ["backup", "restore", *args], input=answer)


def _lose_everything(root: Path) -> None:
    (root / "docs" / "a.md").write_text("new a")
    (root / "docs" / "guides" / "run.sh").unlink()


@pytest.mark.parametrize("encrypted", [False, True])
def test_it_asks_before_replacing(root: Path, encrypted: bool) -> None:
    archive = _backup(root, encrypt_archive_flag=encrypted)
    _lose_everything(root)

    result = _restore(archive, answer="n\n")
    assert "docs/a.md" in result.output and "Nothing was restored" in result.output
    assert (root / "docs" / "a.md").read_text() == "new a"
    assert not (root / "docs" / "guides" / "run.sh").exists()

    result = _restore(archive, answer="y\n")
    assert result.exit_code == 0 and "Restored 2" in result.output, result.output
    assert (root / "docs" / "a.md").read_text() == "old a"
    assert (root / "docs" / "guides" / "run.sh").stat().st_mode & 0o777 == 0o755


def test_keep_existing_only_adds(root: Path) -> None:
    archive = _backup(root)
    _lose_everything(root)
    assert "Restored 1" in _restore(archive, "--keep-existing").output  # nothing to ask
    assert (root / "docs" / "a.md").read_text() == "new a"
    assert (root / "docs" / "guides" / "run.sh").exists()


def test_a_folder_of_the_backup(root: Path) -> None:
    archive = _backup(root)
    _lose_everything(root)
    assert _restore(archive, "docs/guides/").exit_code == 0
    assert (root / "docs" / "a.md").read_text() == "new a"
    assert (root / "docs" / "guides" / "run.sh").exists()


@pytest.mark.parametrize("args", [("--dry-run",), ("--dry-run", "--yes"), ("--json",)])
def test_without_restoring(root: Path, args: tuple[str, ...]) -> None:
    archive = _backup(root)
    _lose_everything(root)
    result = _restore(archive, *args)
    assert result.exit_code == 0 and "docs/guides/run.sh" in result.output
    if "--json" in args:
        assert json.loads(result.output)["replaced"] == ["docs/a.md"]
    assert not (root / "docs" / "guides" / "run.sh").exists()


def test_mistakes(root: Path) -> None:
    archive = _backup(root)
    for args, message in (
        (("docs/.backup/nope.tar.gz",), "not found"),
        ((archive, "docs/nope"), "Not in this backup: docs/nope"),
        ((archive, "--encrypt", "--decrypt"), "not both"),
        ((archive, "--encrypt", "--keep-existing"), "doesn't work with"),
    ):
        result = _restore(*args, "--yes")
        assert result.exit_code == 1 and message in result.output, result.output


def test_encrypt_then_decrypt(root: Path) -> None:
    archive = _backup(root)
    assert _restore(archive, "docs/a.md", "--encrypt").exit_code == 0
    assert (root / "docs" / "a.md.enc").exists()

    encrypted = str(create_backup(root, "docs", ["docs/a.md.enc"], custom_name="enc")["full_path"])
    (root / "docs" / "a.md").unlink()
    result = _restore(encrypted, "--decrypt")
    assert result.exit_code == 0, result.output
    assert (root / "docs" / "a.md").read_text() == "old a"


def test_a_file_that_cannot_be_decrypted_is_reported(root: Path) -> None:
    (root / "docs" / "bad.enc").write_bytes(b"not encrypted")
    archive = str(create_backup(root, "docs", ["docs/bad.enc", "docs/a.md"])["full_path"])
    result = _restore(archive, "--decrypt", "--yes")
    assert result.exit_code == 1 and "docs/bad.enc:" in result.output
    assert "Restored 1" in result.output
    assert not (root / "docs" / "bad").exists()


def test_a_damaged_backup_does_not_wipe_the_folder(root: Path) -> None:
    archive = root / _backup(root)
    archive.write_bytes(archive.read_bytes()[:60])
    path = str(archive.relative_to(root))
    result = restore_backup(root, path, wipe_first=True, target_folder="docs")
    assert "Failed to read archive" in result["error"]
    assert (root / "docs" / "a.md").read_text() == "old a"


def test_a_file_outside_the_project_is_refused(root: Path) -> None:
    archive = root / "evil.tar.gz"
    with tarfile.open(archive, "w:gz") as tar:
        member = tarfile.TarInfo("../evil.txt")
        member.size = 1
        tar.addfile(member, BytesIO(b"x"))
    result = _restore("evil.tar.gz", "--yes")
    assert result.exit_code == 1 and "outside the project" in result.output
    assert not (root.parent / "evil.txt").exists()


def test_the_list_says_how_to_restore(root: Path) -> None:
    archive = _backup(root)
    assert f"backup restore {archive}" in CliRunner().invoke(cli, ["backup", "list", "docs"]).output
