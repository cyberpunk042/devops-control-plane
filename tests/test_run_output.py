"""
What `run` and `testing run` say: the reason of a failure, and what would run.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from click.testing import CliRunner

from devops_control_plane.core.models.action import Receipt
from devops_control_plane.core.services.dependency_mgr import venv_info
from devops_control_plane.core.services.testing.run import _parse_pytest_output, run_tests
from devops_control_plane.main import cli


@pytest.fixture
def config(tmp_path: Path) -> list[str]:
    """Options for a project with one module."""
    path = tmp_path / "project.yml"
    path.write_text("name: x\nmodules: [{name: app, path: ., stack: python}]\n")
    return ["--config", str(path)]


@pytest.fixture
def command(monkeypatch):
    """Replace the command that every module runs."""
    from devops_control_plane.core.use_cases import run as use_case

    build = use_case.build_actions

    def _set(value: str) -> None:
        def _build(*args, **kwargs):
            plan = build(*args, **kwargs)
            for action in plan.actions:
                action.params["command"] = value
            return plan

        monkeypatch.setattr(use_case, "build_actions", _build)

    return _set


# ── run ─────────────────────────────────────────────────────────────


def test_failure_shows_both_outputs(config, command):
    command("echo 'assert 1 == 2'; echo 'What went wrong' >&2; exit 1")
    result = CliRunner().invoke(cli, [*config, "run", "test"])
    assert result.exit_code == 1
    assert "│ $ echo" in result.output
    assert "│ assert 1 == 2" in result.output
    assert "│ What went wrong" in result.output
    assert "0/1 succeeded" in result.output


def test_long_output_keeps_what_matters(config, command):
    command("seq 100 | sed 's/^/out /'; seq 100 | sed 's/^/err /' >&2; exit 1")
    output = CliRunner().invoke(cli, [*config, "run", "test"]).output.splitlines()
    shown = [ln.split("│ ")[1] for ln in output if "│ " in ln]
    assert shown[1:3] == ["… (80 earlier lines)", "out 81"]
    assert shown[-2:] == ["err 20", "… (80 more lines)"]

    everything = CliRunner().invoke(cli, ["-v", *config, "run", "test"]).output
    assert "out 1\n" in everything and "err 100" in everything


def test_a_silent_failure_still_says_something():
    receipt = Receipt.failure("shell", "x", "Command exited with code 3", metadata={"command": "x"})
    assert receipt.explain() == ["$ x", "Command exited with code 3"]


def test_dry_run_shows_the_command(config, command, tmp_path):
    command(f"touch {tmp_path / 'ran'}")
    result = CliRunner().invoke(cli, [*config, "run", "test", "--dry-run"])
    assert result.exit_code == 0
    assert f"Would run: touch {tmp_path / 'ran'}" in result.output
    assert "Result: 1 command(s) would run" in result.output
    assert not (tmp_path / "ran").exists()


def test_tools_of_the_project_environment_come_first(config, command, tmp_path):
    bin_dir = tmp_path / ".venv" / "bin"
    bin_dir.mkdir(parents=True)
    (tmp_path / ".venv" / "pyvenv.cfg").touch()
    for name in ("python", "my-tool"):
        (bin_dir / name).write_text("#!/bin/sh\necho from-the-project; exit 1\n")
        (bin_dir / name).chmod(0o755)
    command("my-tool")
    assert "from-the-project" in CliRunner().invoke(cli, [*config, "run", "test"]).output


def test_path_is_untouched_without_an_environment(tmp_path, monkeypatch):
    monkeypatch.setattr(venv_info, "project_python", lambda _root: "/usr/bin/python3")
    assert venv_info.tool_path(tmp_path) == os.environ["PATH"]


# ── testing run ─────────────────────────────────────────────────────


@pytest.mark.parametrize(("line", "expected"), [
    ("2 failed, 10 passed, 1 skipped, 1 error in 3.45s", (10, 2, 1, 1)),
    ("===== 10 passed, 2 warnings in 61.20s (0:01:01) =====", (10, 0, 0, 0)),
    ("2 errors in 0.12s", (0, 0, 2, 0)),
])
def test_summary(line, expected):
    result = _parse_pytest_output(f"!! Interrupted: 9 errors during collection !!\n{line}\n", 1)
    assert tuple(result[k] for k in ("passed", "failed", "errors", "skipped")) == expected


@pytest.fixture
def pytest_here(monkeypatch):
    """Run the tests of a sample project with the Python of this test suite."""
    import sys

    from devops_control_plane.core.services.testing import run

    monkeypatch.setattr(run, "project_python", lambda _root: sys.executable)


def test_failures_have_their_reason(tmp_path, pytest_here):
    (tmp_path / "test_import.py").write_text("import not_installed\n")
    result = run_tests(tmp_path)
    assert result["errors"] == 1
    [failure] = result["failures"]
    assert failure["name"] == "test_import.py"
    assert "No module named 'not_installed'" in failure["output"]

    (tmp_path / "test_import.py").write_text(
        "class TestIt:\n    def test_sum(self):\n        assert 1 + 1 == 3\n"
        "def test_ok():\n    pass\n",
    )
    result = run_tests(tmp_path)
    assert (result["passed"], result["failed"]) == (1, 1)
    assert result["failures"][0]["name"] == "test_import.py::TestIt::test_sum"
    assert "assert (1 + 1) == 3" in result["failures"][0]["output"]

    (tmp_path / "project.yml").write_text("name: x\n")
    output = CliRunner().invoke(
        cli, ["--config", str(tmp_path / "project.yml"), "testing", "run"],
    ).output
    assert "assert (1 + 1) == 3" in output


def test_when_pytest_cannot_work(tmp_path, pytest_here, monkeypatch):
    assert "found no tests" in run_tests(tmp_path)["error"]
    assert "gone.py" in run_tests(tmp_path, file_path="gone.py")["error"]

    fake = tmp_path / "python"
    fake.write_text("#!/bin/sh\necho 'python: No module named pytest' >&2; exit 1\n")
    fake.chmod(0o755)
    from devops_control_plane.core.services.testing import run
    monkeypatch.setattr(run, "project_python", lambda _root: str(fake))
    assert run_tests(tmp_path)["error"] == f"pytest isn't installed for {fake}"
