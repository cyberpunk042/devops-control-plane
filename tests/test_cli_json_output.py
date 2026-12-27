"""`--json` prints JSON and nothing else, so that scripts can read it."""

from __future__ import annotations

import ast
import json
from pathlib import Path

import pytest
from click.testing import CliRunner

import devops_control_plane.ui.cli as cli_package
from devops_control_plane.main import cli

CLI_DIR = Path(cli_package.__file__).parent


@pytest.fixture()
def project(tmp_path: Path) -> Path:
    (tmp_path / "project.yml").write_text("name: shop\n")
    (tmp_path / "README.md").write_text("# Shop\n")
    return tmp_path


@pytest.mark.parametrize("command", [
    "docs links",
    "k8s validate",
    "metrics health",
    "security scan",
    "security posture",
])
def test_output_is_only_json(project: Path, command: str) -> None:
    result = CliRunner().invoke(
        cli, ["--config", str(project / "project.yml"), *command.split(), "--json"],
    )
    assert isinstance(json.loads(result.stdout), dict)


def test_pages_build(project: Path, monkeypatch) -> None:
    from devops_control_plane.core.services import pages_engine
    from devops_control_plane.core.services.pages_builders.base import BuildResult

    monkeypatch.setattr(
        pages_engine, "build_segment",
        lambda *_, **__: BuildResult(ok=True, segment="docs"),
    )
    config = ["--config", str(project / "project.yml")]
    result = CliRunner().invoke(cli, [*config, "pages", "build", "docs", "--json"])
    assert json.loads(result.stdout)["ok"] is True


def _prints_before_json(function: ast.FunctionDef) -> list[int]:
    """Lines that print, whatever the options, before the function looks at as_json."""
    lines = []
    for statement in function.body:
        if "if as_json:" in ast.unparse(statement):
            break
        if isinstance(statement, ast.Expr):
            code = ast.unparse(statement)
            if code.startswith(("click.echo", "click.secho")) and "err=True" not in code:
                lines.append(statement.lineno)
    return lines


def test_no_command_prints_before_its_json() -> None:
    found = [
        f"{path.relative_to(CLI_DIR)}:{line} ({node.name})"
        for path in sorted(CLI_DIR.rglob("*.py"))
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8")))
        if isinstance(node, ast.FunctionDef) and any(a.arg == "as_json" for a in node.args.args)
        for line in _prints_before_json(node)
    ]
    assert not found, "Guard these with `if not as_json:`"


@pytest.mark.parametrize(("command", "function", "result"), [
    ("build docs", "build_segment", None),
    ("merge", "merge_segments", {"segments_merged": [], "errors": ["docs isn't built"]}),
    ("deploy", "deploy_to_ghpages", {"ok": False, "error": "nothing to deploy"}),
    ("ci", "generate_ci_workflow", {"ok": False, "error": "no segment"}),
])
def test_failed_pages_command_exits_with_an_error(
    project: Path, monkeypatch, command: str, function: str, result: dict | None,
) -> None:
    from devops_control_plane.core.services import pages_engine
    from devops_control_plane.core.services.pages_builders.base import BuildResult

    failed = result or BuildResult(ok=False, segment="docs", error="broken")
    monkeypatch.setattr(pages_engine, function, lambda *_, **__: failed)
    config = ["--config", str(project / "project.yml")]
    run = CliRunner().invoke(cli, [*config, "pages", *command.split(), "--json"])
    assert run.exit_code == 1
    assert isinstance(json.loads(run.stdout), dict)
