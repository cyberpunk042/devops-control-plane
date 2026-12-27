"""Regression tests for names lost when modules were split into packages.

Several function bodies were moved without the imports they use. The resulting
NameErrors were mostly swallowed by ``except Exception``, so features failed
silently. Each test runs one real code path that used to hit such a name.
"""

from __future__ import annotations

import hashlib
import sys
import tarfile
from pathlib import Path

import pytest


def _make_backup(root: Path) -> str:
    """Create docs/new.md plus a backup archive containing docs/old.md."""
    docs = root / "docs"
    (docs / ".backup").mkdir(parents=True)
    old = docs / "old.md"
    old.write_text("old")
    archive = docs / ".backup" / "backup_1.tar.gz"
    with tarfile.open(archive, "w:gz") as tar:
        tar.add(old, arcname="docs/old.md")
    old.unlink()
    (docs / "new.md").write_text("new")
    return str(archive.relative_to(root))


def test_restore_wipe_first_deletes_existing_files(tmp_path: Path) -> None:
    from devops_control_plane.core.services.backup.restore import restore_backup

    backup = _make_backup(tmp_path)
    result = restore_backup(tmp_path, backup, wipe_first=True, target_folder="docs")

    assert "error" not in result
    assert not (tmp_path / "docs" / "new.md").exists()
    assert (tmp_path / "docs" / "old.md").read_text() == "old"
    # The safety backup must hold what was wiped.
    safety = list((tmp_path / "docs" / ".backup").glob("*_pre_wipe.tar.gz"))
    assert len(safety) == 1
    with tarfile.open(safety[0]) as tar:
        assert "docs/new.md" in tar.getnames()


def test_wipe_folder_deletes_selected_files(tmp_path: Path) -> None:
    from devops_control_plane.core.services.backup.restore import wipe_folder

    _make_backup(tmp_path)
    result = wipe_folder(tmp_path, "docs", ["docs/new.md"])

    assert "error" not in result
    assert not (tmp_path / "docs" / "new.md").exists()


def test_security_posture_runs_every_scan(tmp_path: Path) -> None:
    from devops_control_plane.core.services.security.posture import security_posture

    (tmp_path / "app.py").write_text("x = 1\n")
    checks = {c["name"]: c for c in security_posture(tmp_path)["checks"]}

    assert not [c for c in checks.values() if "is not defined" in str(c)]
    assert any("No secrets found" in c["details"] for c in checks.values())


def test_download_step_verifies_checksum(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from devops_control_plane.core.services.tool_install.execution.step_executors import (
        _execute_download_step,
    )

    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    source = tmp_path / "source.bin"
    source.write_bytes(b"payload")
    dest = tmp_path / "out" / "file.bin"
    step = {"url": source.as_uri(), "dest": str(dest), "size_bytes": 7}

    digest = hashlib.sha256(b"payload").hexdigest()
    result = _execute_download_step({**step, "checksum": f"sha256:{digest}"})
    assert result["ok"], result
    assert dest.read_bytes() == b"payload"

    dest.unlink()
    result = _execute_download_step({**step, "checksum": "sha256:" + "0" * 64})
    assert not result["ok"]
    assert "Checksum mismatch" in result["error"]


def test_shell_config_step_writes_profile(tmp_path: Path) -> None:
    from devops_control_plane.core.services.tool_install.execution.step_executors import (
        _execute_shell_config_step,
    )

    rc = tmp_path / ".bashrc"
    result = _execute_shell_config_step(
        {"shell_type": "bash", "file": str(rc), "path_append": ["/opt/x/bin"]}
    )
    assert result["ok"], result
    assert 'export PATH="/opt/x/bin:$PATH"' in rc.read_text()


def test_config_template_step_renders(tmp_path: Path) -> None:
    from devops_control_plane.core.services.tool_install.execution.step_executors import (
        _execute_config_step,
    )

    target = tmp_path / "app.conf"
    result = _execute_config_step({
        "action": "template",
        "file": str(target),
        "path": str(target),
        "template": "port={port}",
        "inputs": [{"id": "port", "type": "number", "default": 8000}],
        "needs_sudo": False,
    })
    assert result["ok"], result
    assert target.read_text().strip() == "port=8000"


def test_failed_override_install_returns_error() -> None:
    from devops_control_plane.core.services.tool_install.orchestration.orchestrator import (
        install_tool,
    )

    result = install_tool(
        "ruff", override_command=[sys.executable, "-c", "raise SystemExit(3)"]
    )
    assert result["ok"] is False
    assert "error" in result


def test_mediator_index_status_route() -> None:
    from devops_control_plane.ui.web.server import create_app

    # Importing the server also compiles every route module, which is what
    # failed on Python 3.11 (backslash inside an f-string expression).
    app = create_app(project_root=Path(__file__).parent.parent)
    response = app.test_client().get("/api/mediator/index/status")
    assert response.status_code == 200, response.get_json()
