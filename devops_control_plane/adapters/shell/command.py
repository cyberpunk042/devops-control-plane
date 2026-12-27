"""
Shell command adapter — execute arbitrary shell commands.

This is the most fundamental adapter: it runs commands and captures
their output. Most other adapters are built on top of this pattern.
"""

from __future__ import annotations

import contextlib
import logging
import os
import shutil
import signal
import subprocess
import time
from pathlib import Path

from devops_control_plane.adapters.base import Adapter, ExecutionContext
from devops_control_plane.core.models.action import Receipt
from devops_control_plane.core.services.dependency_mgr.venv_info import tool_path

logger = logging.getLogger(__name__)


def _run_captured(
    args: str | list[str], shell: bool, cwd: str, env: dict[str, str], timeout: float | None,
) -> subprocess.CompletedProcess[str]:
    """Run a command and keep its output.

    It gets a session of its own, so that everything it started can be stopped
    with it: ending only the shell would leave a server or a test running.
    """
    with subprocess.Popen(
        args, shell=shell, cwd=cwd, env=env, text=True, start_new_session=True,
        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
    ) as process:
        try:
            stdout, stderr = process.communicate(timeout=timeout)
        except BaseException:  # time out, or Ctrl+C, which only reaches this process
            with contextlib.suppress(ProcessLookupError):
                os.killpg(process.pid, signal.SIGKILL)
            raise
    return subprocess.CompletedProcess(args, process.returncode, stdout, stderr)


def _run_in_terminal(args: str | list[str], shell: bool, cwd: str, env: dict[str, str]) -> int:
    """Run a command that uses the terminal itself. Returns its exit code.

    Ctrl+C is the way to stop a server: it reaches the command, and isn't a failure.
    """
    with subprocess.Popen(args, shell=shell, cwd=cwd, env=env) as process:
        stopped = False
        while True:
            try:
                code = process.wait()
                return 0 if stopped else code
            except KeyboardInterrupt:
                stopped = True


class ShellCommandAdapter(Adapter):
    """Execute shell commands and capture output.

    Action params:
        command (str): The command to execute.
        shell (bool): Whether to run through shell (default: True).
        timeout (int): Timeout in seconds (default: 300). None = no limit.
        cwd (str): Override working directory (default: context.working_dir).
        interactive (bool): Give the terminal to the command, which can then
            show its output, read the keyboard and run until it's stopped.
    """

    @property
    def name(self) -> str:
        return "shell"

    def is_available(self) -> bool:
        # Shell is always available on Unix systems
        return shutil.which("sh") is not None

    def validate(self, context: ExecutionContext) -> tuple[bool, str]:
        command = context.action.params.get("command", "")
        if not command:
            return False, "Missing required param: 'command'"

        # Optionally validate working directory exists
        cwd = context.action.params.get("cwd", context.working_dir)
        if cwd and not Path(cwd).is_dir():
            return False, f"Working directory does not exist: {cwd}"

        return True, ""

    def execute(self, context: ExecutionContext) -> Receipt:
        command = context.action.params.get("command", "")
        use_shell = context.action.params.get("shell", True)
        timeout = context.action.params.get("timeout", 300)
        cwd = context.action.params.get("cwd", context.working_dir)

        logger.debug("Executing: %s (cwd=%s)", command, cwd)
        start = time.monotonic()
        args = command if use_shell else command.split()
        env = {**context.command_env, "PATH": tool_path(Path(context.project_root))}

        try:
            if context.action.params.get("interactive"):
                code = _run_in_terminal(args, use_shell, cwd, env)
                result = subprocess.CompletedProcess(args, code, "", "")
            else:
                result = _run_captured(args, use_shell, cwd, env, timeout)

            elapsed_ms = int((time.monotonic() - start) * 1000)
            output = result.stdout.strip()
            stderr = result.stderr.strip()

            if result.returncode == 0:
                return Receipt.success(
                    adapter=self.name,
                    action_id=context.action.id,
                    output=output,
                    duration_ms=elapsed_ms,
                    metadata={
                        "command": command,
                        "return_code": result.returncode,
                        "stderr": stderr,
                    },
                )
            else:
                return Receipt.failure(
                    adapter=self.name,
                    action_id=context.action.id,
                    error=stderr or f"Command exited with code {result.returncode}",
                    duration_ms=elapsed_ms,
                    metadata={
                        "command": command,
                        "return_code": result.returncode,
                        "stdout": output,
                    },
                )

        except subprocess.TimeoutExpired:
            return Receipt.failure(
                adapter=self.name,
                action_id=context.action.id,
                error=f"Stopped after {timeout}s, its time limit. For a longer one: "
                      "'controlplane run --timeout', or run.timeout in project.yml",
                metadata={"command": command, "timeout": timeout},
            )
        except Exception as e:
            return Receipt.failure(
                adapter=self.name,
                action_id=context.action.id,
                error=f"Command execution error: {e}",
                metadata={"command": command},
            )
