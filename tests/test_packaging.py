"""Behaviour that matters when the app is installed instead of run from a checkout."""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

from devops_control_plane import __version__
from devops_control_plane.core import context
from devops_control_plane.core.services import server_lifecycle
from devops_control_plane.core.services.git import ops as git_ops

REPO = Path(__file__).parent.parent


def test_versions_match():
    project = tomllib.loads((REPO / "pyproject.toml").read_text())["project"]
    assert project["version"] == __version__


def test_web_without_flask_says_how_to_install():
    code = "import sys; sys.modules['flask'] = None; from devops_control_plane.main import cli; cli(['web'])"
    result = subprocess.run(
        [sys.executable, "-c", code], cwd=REPO, capture_output=True, text=True, timeout=60,
    )
    assert result.returncode == 1
    assert "devops-control-plane[web]" in result.stderr


@pytest.fixture
def project(tmp_path, monkeypatch):
    monkeypatch.setattr(context, "_project_root", tmp_path)
    monkeypatch.setenv("GH_TOKEN", "")
    return tmp_path


def test_token_is_kept_in_the_managed_project(project):
    git_ops.store_gh_token("abc")
    assert "GH_TOKEN=abc" in (project / ".env").read_text()
    os.environ["GH_TOKEN"] = ""
    assert git_ops.get_stored_gh_token() == "abc"


def test_token_is_not_written_without_a_project(project, monkeypatch):
    monkeypatch.setattr(context, "_project_root", None)
    written: list[Path] = []
    monkeypatch.setattr(Path, "write_text", lambda self, *a, **k: written.append(self))
    git_ops.store_gh_token("abc")
    assert os.environ["GH_TOKEN"] == "abc"
    assert written == []


class _Exited(BaseException):
    pass


@pytest.mark.parametrize("supervised", [False, True])
def test_restart(project, monkeypatch, supervised):
    """Without manage.sh the server must start itself again."""
    handlers = {}
    calls = []

    def stop(*args):
        calls.append(args)
        raise _Exited

    monkeypatch.setattr(signal, "signal", lambda sig, fn: handlers.setdefault(sig, fn))
    monkeypatch.setattr(os, "_exit", stop)
    monkeypatch.setattr(os, "execv", stop)
    monkeypatch.setattr(sys, "orig_argv", ["python", "/bin/controlplane", "web"])
    monkeypatch.setattr(server_lifecycle, "_restart_requested", True)
    monkeypatch.setattr(server_lifecycle, "_restart_cwd", str(project))
    monkeypatch.chdir(project)
    if supervised:
        monkeypatch.setenv("DCP_SUPERVISED", "1")
    else:
        monkeypatch.delenv("DCP_SUPERVISED", raising=False)
    signal_file = project / ".restart-signal"
    signal_file.write_text("")
    read_end, write_end = os.pipe()
    os.set_inheritable(read_end, True)
    monkeypatch.setenv("WERKZEUG_SERVER_FD", str(read_end))

    server_lifecycle.install_signal_handlers()
    with pytest.raises(_Exited):
        handlers[signal.SIGTERM](signal.SIGTERM, None)

    if supervised:
        assert calls == [(42,)]
        assert signal_file.exists()  # manage.sh reads it
    else:
        assert calls == [(sys.executable, [sys.executable, "/bin/controlplane", "web"])]
        assert not signal_file.exists()
        assert not os.get_inheritable(read_end)  # or the port stays occupied
    os.close(read_end)
    os.close(write_end)
