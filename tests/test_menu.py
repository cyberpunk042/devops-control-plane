"""controlplane menu — in a real terminal, since that is what it's for."""

from __future__ import annotations

import os
import pty
import select
import signal
import subprocess
import sys
import time
from collections.abc import Iterator
from pathlib import Path

import pytest
from click.testing import CliRunner

from devops_control_plane.main import cli

ASKS = "q = quit) > "


class Terminal:
    """A program running in a terminal of its own."""

    def __init__(self, folder: Path, *args: str) -> None:
        self.output = ""
        self._pid, self._fd = pty.fork()
        if self._pid == 0:  # the program
            os.chdir(folder)
            os.environ.update({"TERM": "dumb", "COLUMNS": "120"})
            os.execv(sys.executable, [sys.executable, "-m", "devops_control_plane.main", *args])

    def expect(self, text: str, seconds: float = 60) -> str:
        """What was printed up to *text*, which must come."""
        end = time.monotonic() + seconds
        while text not in self.output:
            ready, _, _ = select.select([self._fd], [], [], max(0, end - time.monotonic()))
            assert ready, f"{text!r} didn't come:\n{self.output}"
            try:
                data = os.read(self._fd, 65536)
            except OSError:  # it ended
                data = b""
            assert data, f"ended without {text!r}:\n{self.output}"
            self.output += data.decode(errors="replace").replace("\r\n", "\n")
        before, _, self.output = self.output.partition(text)
        return before

    def type(self, line: str) -> None:
        os.write(self._fd, line.encode() + b"\n")

    def ctrl_c(self) -> None:
        os.write(self._fd, b"\x03")

    def close(self) -> int:
        """Wait for the end. Returns the exit code."""
        for _ in range(200):
            pid, status = os.waitpid(self._pid, os.WNOHANG)
            if pid:
                os.close(self._fd)
                return os.waitstatus_to_exitcode(status)
            time.sleep(0.05)
        os.kill(self._pid, signal.SIGKILL)
        os.waitpid(self._pid, 0)
        os.close(self._fd)
        pytest.fail(f"still running:\n{self.output}")


@pytest.fixture()
def folder(tmp_path: Path) -> Iterator[Path]:
    (tmp_path / "go.mod").write_text("module x\n")
    (tmp_path / "docs").mkdir()
    (tmp_path / "project.yml").write_text("name: shop\nmodules:\n  - {name: x, path: ., stack: go}\n")
    yield tmp_path


def test_menu(folder: Path) -> None:
    terminal = Terminal(folder, "menu")
    screen = terminal.expect(ASKS)
    assert "shop" in screen
    # Every group is in the menu
    for name, command in cli.commands.items():
        if hasattr(command, "commands"):
            assert f"{name:<13}" in screen

    terminal.type("1")
    assert "$ controlplane status" in terminal.expect(ASKS)

    # A command that fails leads back to the menu
    terminal.type("config module remove nope")
    assert "No module 'nope'" in terminal.expect(ASKS)

    # Through a group, with an argument that it needs
    terminal.type("backup")
    terminal.expect(ASKS)
    terminal.type("list")
    terminal.expect("FOLDER (b = back): ")
    terminal.type("docs")
    terminal.expect("b = back): ")
    terminal.type("?")
    assert "--check-release" in terminal.expect("b = back): ")
    terminal.type("")
    assert "No backups found in docs" in terminal.expect(ASKS)
    terminal.type("b")
    terminal.expect(ASKS)

    terminal.type("nope")
    assert "Unknown command: nope" in terminal.expect(ASKS)
    terminal.type("q")
    assert terminal.close() == 0


def test_ctrl_c_stops_the_command_and_not_the_menu(folder: Path) -> None:
    (folder / "project.yml").write_text("name: shop\nmodules:\n  - {name: x, path: ., stack: go-gin}\n")
    (folder / "bin").mkdir()
    fake = folder / "bin" / "go"
    fake.write_text("#!/bin/sh\necho listening\nexec sleep 60\n")
    fake.chmod(0o755)
    before = os.environ["PATH"]
    os.environ["PATH"] = f"{folder / 'bin'}{os.pathsep}{before}"
    try:
        terminal = Terminal(folder, "menu")
    finally:
        os.environ["PATH"] = before
    terminal.expect(ASKS)
    terminal.type("run serve")
    terminal.expect("listening\n")
    terminal.ctrl_c()
    assert "1/1 succeeded" in terminal.expect(ASKS)
    terminal.ctrl_c()
    assert terminal.close() == 0


def test_it_needs_a_terminal() -> None:
    result = CliRunner().invoke(cli, ["menu"])
    assert result.exit_code == 1 and "needs a terminal" in result.output
    done = subprocess.run(
        [sys.executable, "-m", "devops_control_plane.main", "menu"],
        stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=60,
    )
    assert done.returncode == 1 and "Traceback" not in done.stderr
