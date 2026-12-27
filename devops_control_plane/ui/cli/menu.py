"""
Terminal menu — pick a command instead of remembering it.

It's built from the commands themselves, so it always has all of them. Each one
runs as its own process, exactly as if it had been typed: one that fails, or is
stopped with Ctrl+C, leads back to the menu.
"""

from __future__ import annotations

import contextlib
import os
import shlex
import signal
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path

import click

from devops_control_plane import __version__

# The most used ones, first
_COMMON: tuple[tuple[str, str], ...] = (
    ("status", "Project overview"),
    ("detect", "Find modules and their stacks"),
    ("run test", "Run the tests"),
    ("run lint", "Check the code"),
    ("health", "Health of the control plane"),
    ("config check", "Check project.yml"),
    ("web", "Start the dashboard"),
)


class _LeaveError(Exception):
    """The user wants to close the menu."""


def _ask(prompt: str) -> str:
    try:
        answer = input(prompt).strip()
    except (EOFError, KeyboardInterrupt):
        click.echo()
        raise _LeaveError from None
    if answer.lower() in ("q", "quit", "exit"):
        raise _LeaveError
    return answer


def _row(key: str, name: str, text: str) -> None:
    click.echo(f"  {click.style(f'{key:>2}', fg='cyan')}  {click.style(f'{name:<13}', bold=True)} {text}")


class Menu:
    """The menu of a command tree."""

    def __init__(self, root: click.Group, config_path: Path | None) -> None:
        self._root = root
        self._config = config_path
        self._ctx = click.Context(root, info_name="controlplane")

    # ── Commands ────────────────────────────────────────────────

    def _run(self, args: list[str]) -> None:
        """Run a command as if it had been typed."""
        click.secho(f"\n  $ controlplane {shlex.join(args)}", dim=True)
        # Started the way the menu was, up to the arguments
        launcher = sys.orig_argv[1:len(sys.orig_argv) - len(sys.argv) + 1]
        config = ["--config", str(self._config)] if self._config else []
        env = {k: v for k, v in os.environ.items() if k != "DCP_SUPERVISED"}
        # Ctrl+C stops the command, not the menu
        previous = signal.signal(signal.SIGINT, lambda *_: None)
        try:
            subprocess.run(
                [sys.executable, *launcher, *config, *args], env=env, check=False,
            )
        finally:
            signal.signal(signal.SIGINT, previous)
        click.echo()

    def _commands(self, group: click.Group) -> list[tuple[str, click.Command]]:
        found = ((name, group.get_command(self._ctx, name)) for name in group.list_commands(self._ctx))
        return [(name, cmd) for name, cmd in found if cmd is not None and not cmd.hidden]

    def _open(self, path: list[str], command: click.Command) -> None:
        """Show a group, or ask what a command needs and run it."""
        if isinstance(command, click.Group):
            self._show_group(path, command)
            return

        args: list[str] = []
        click.echo(f"\n  {click.style('controlplane ' + ' '.join(path), bold=True)}"
                   f" — {command.get_short_help_str(100)}")
        required = [p for p in command.params if p.required]
        for param in required:
            answer = ""
            while not answer:
                answer = _ask(f"  {param.human_readable_name} (b = back): ")
            if answer == "b":
                return
            try:
                values = shlex.split(answer) if param.nargs != 1 else [answer]
            except ValueError as e:
                click.secho(f"  {e}", fg="yellow")
                return
            if isinstance(param, click.Option):
                args += [param.opts[0], *values]
            else:
                args += values

        if len(command.params) > len(required):
            while True:
                answer = _ask("  Options (Enter = none, ? = list, b = back): ")
                if answer == "b":
                    return
                if answer != "?":
                    break
                click.echo()
                click.echo(command.get_help(click.Context(command, info_name=" ".join(path))))
                click.echo()
            try:
                args += shlex.split(answer)
            except ValueError as e:
                click.secho(f"  {e}", fg="yellow")
                return
        self._run([*path, *args])

    # ── Screens ─────────────────────────────────────────────────

    def _show_group(self, path: list[str], group: click.Group) -> None:
        commands = self._commands(group)
        while True:
            click.secho(f"\n  {' '.join(path)}", fg="cyan", bold=True)
            for number, (name, command) in enumerate(commands, 1):
                _row(str(number), name, command.get_short_help_str(70))
            answer = _ask("\n  Number or name (b = back, q = quit) > ")
            if answer in ("b", ""):
                return
            for number, (name, command) in enumerate(commands, 1):
                if answer in (str(number), name):
                    self._open([*path, name], command)
                    break
            else:
                click.secho(f"  Unknown choice: {answer}", fg="yellow")

    def _header(self) -> None:
        from devops_control_plane.core.config.loader import (
            ConfigError,
            find_project_file,
            load_project,
        )

        click.echo()
        click.secho(f"  ⚡ DevOps Control Plane {__version__}", fg="blue", bold=True)
        config = self._config or find_project_file()
        if config is None:
            click.secho(f"  No project.yml in {Path.cwd()}: start with i", fg="yellow")
            return
        try:
            click.echo(f"  {load_project(config).name} — {config.parent.resolve()}")
        except ConfigError as e:
            click.secho(f"  {str(e).splitlines()[0]}", fg="yellow")

    def show(self) -> None:
        """Show the main menu until the user leaves it."""
        common = [(name, text) for name, text in _COMMON]
        groups = [(n, c) for n, c in self._commands(self._root) if isinstance(c, click.Group)]
        try:
            while True:
                self._header()
                click.echo()
                _row("i", "init", "Create project.yml")
                for number, (name, text) in enumerate(common, 1):
                    _row(str(number), name, text)
                _row("r", "run …", "Run something else, such as build or format")
                click.echo()
                for number, (name, command) in enumerate(groups, len(common) + 1):
                    _row(str(number), name, command.get_short_help_str(70))
                self._choose(_ask("\n  Number, or a command such as 'git status' (q = quit) > "),
                             common, groups)
        except _LeaveError:
            click.echo()

    def _choose(
        self, answer: str, common: Sequence[tuple[str, str]],
        groups: Sequence[tuple[str, click.Command]],
    ) -> None:
        if not answer:
            return
        if answer.lower() == "i":
            self._run(["init"])
        elif answer.lower() == "r":
            self._open(["run"], self._root.commands["run"])
        elif answer.isdigit():
            number = int(answer) - 1
            if 0 <= number < len(common):
                self._run(common[number][0].split())
            elif 0 <= number - len(common) < len(groups):
                name, group = groups[number - len(common)]
                self._open([name], group)
            else:
                click.secho(f"  Unknown choice: {answer}", fg="yellow")
        else:
            self._typed(answer)

    def _typed(self, line: str) -> None:
        """A command written in full, or the name of a group."""
        try:
            words = shlex.split(line)
        except ValueError as e:
            click.secho(f"  {e}", fg="yellow")
            return
        if words and words[0] == "controlplane":
            words = words[1:]
        if not words:
            return
        command = self._root.get_command(self._ctx, words[0])
        if command is None:
            click.secho(f"  Unknown command: {words[0]}", fg="yellow")
        elif words[0] == "menu":
            click.secho("  This is the menu.", fg="yellow")
        elif isinstance(command, click.Group) and len(words) == 1:
            self._open(words, command)
        else:
            self._run(words)


@click.command()
@click.pass_context
def menu(ctx: click.Context) -> None:
    """Choose commands from a menu."""
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        raise click.ClickException(
            "The menu needs a terminal. Run a command directly, such as: controlplane status"
        )
    with contextlib.suppress(ImportError):
        import readline  # noqa: F401 — arrow keys and history in input()

    root = ctx.find_root().command
    assert isinstance(root, click.Group)
    Menu(root, ctx.obj.get("config_path")).show()
