"""The secret scan checks every file, or says which ones it didn't."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest
from click.testing import CliRunner

from devops_control_plane.core.services.security.posture import security_posture
from devops_control_plane.core.services.security.scan import scan_secrets
from devops_control_plane.main import cli

AWS_KEY = "AKIA" + "ABCDEFGHIJKLMNOP"


@pytest.fixture()
def big_project(tmp_path: Path) -> Path:
    (tmp_path / "project.yml").write_text("name: big\n")
    for i in range(600):
        (tmp_path / f"a{i}.txt").write_text("nothing here\n")
    late = tmp_path / "zz"
    late.mkdir()
    (late / "settings.py").write_text(f'KEY_ID = "{AWS_KEY}"\n')
    return tmp_path


def test_secret_after_many_files(big_project: Path) -> None:
    result = scan_secrets(big_project)

    assert [f["file"] for f in result["findings"]] == ["zz/settings.py"]
    assert result["files_scanned"] == 602


def test_secret_after_many_files_with_the_dashboard_index(big_project: Path, monkeypatch) -> None:
    files = [str(p.relative_to(big_project)) for p in sorted(big_project.rglob("*.*"))]

    monkeypatch.setattr(
        "devops_control_plane.core.services.mediator.registrations.index.get_scan_view",
        lambda: SimpleNamespace(_scan=dict.fromkeys(files)),
    )
    assert scan_secrets(big_project)["summary"]["critical"] == 1


def test_large_files_are_reported(tmp_path: Path) -> None:
    (tmp_path / "project.yml").write_text("name: big\n")
    (tmp_path / "dump.sql").write_text("x" * 600_000)

    assert scan_secrets(tmp_path)["files_skipped"] == ["dump.sql"]

    output = CliRunner().invoke(
        cli, ["--config", str(tmp_path / "project.yml"), "security", "scan"],
    ).output
    assert "Not checked" in output
    assert "dump.sql" in output

    check = next(c for c in security_posture(tmp_path)["checks"] if c["name"] == "Secret scanning")
    assert "1 too large to check" in check["details"]


def test_findings_are_unchanged_by_the_quick_check(tmp_path: Path) -> None:
    (tmp_path / "a.py").write_text(
        "x = 1\n"
        f"# {AWS_KEY}\n"
        f"b = '{AWS_KEY}'  # nosec\n"
        f"c = '{AWS_KEY}'\n"
        "password = 'long-enough'\n"
        "password =\n'on the next line'\n"
        f"token = '{'0a' * 16}'\n"
        f"secret: {'Zz9+' * 10}\n"
    )
    result = scan_secrets(tmp_path)

    assert [(f["line"], f["pattern"]) for f in result["findings"]] == [
        (4, "AWS Access Key"), (5, "Password Assignment"),
        (8, "Hex-encoded Secret"), (9, "Base64-encoded Secret"),
    ]
    assert result["summary"]["suppressed"] == 1


@pytest.mark.parametrize("name", [
    ".github/workflows/deploy.yml", ".vscode/settings.json", ".circleci/config.yml", ".npmrc",
])
@pytest.mark.parametrize("dashboard_index", [False, True])
def test_hidden_files_are_checked(
    tmp_path: Path, monkeypatch, name: str, dashboard_index: bool,
) -> None:
    from devops_control_plane.core.services.mediator.registrations import index

    if dashboard_index:  # it leaves hidden files out
        monkeypatch.setattr(index, "get_scan_view", lambda: SimpleNamespace(_scan={}))
    path = tmp_path / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"key: {AWS_KEY}\n")
    assert [f["file"] for f in scan_secrets(tmp_path)["findings"]] == [name]


@pytest.mark.parametrize("folder", [".git", ".venv", ".next", ".state", ".myenv"])
def test_caches_and_packages_are_not_checked(tmp_path: Path, folder: str) -> None:
    (tmp_path / folder / "lib").mkdir(parents=True)
    (tmp_path / folder / "lib" / "a.py").write_text(f'K = "{AWS_KEY}"\n')
    if folder == ".myenv":
        (tmp_path / folder / "pyvenv.cfg").write_text("home = /usr\n")
    assert scan_secrets(tmp_path)["findings"] == []


def test_sensitive_files_in_hidden_folders(tmp_path: Path) -> None:
    from devops_control_plane.core.services.security.scan import detect_sensitive_files

    (tmp_path / ".ssh").mkdir()
    (tmp_path / ".ssh" / "id_rsa").write_text("x")
    assert ".ssh/id_rsa" in [f["path"] for f in detect_sensitive_files(tmp_path)["files"]]
