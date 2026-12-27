"""`posture invalidate` works without the dashboard."""

from __future__ import annotations

from pathlib import Path

import pytest
from click.testing import CliRunner

from devops_control_plane.core.services.mediator import persistence
from devops_control_plane.main import cli


@pytest.fixture()
def project(tmp_path: Path) -> Path:
    (tmp_path / "project.yml").write_text("name: shop\n")
    data = {"posture.platform": {}, "posture.toolchain": {}, "posture.full": {}, "index.peek": {}}
    for node, value in data.items():
        persistence.persist_node(tmp_path, node, value)
    persistence.save_consolidated(tmp_path, data)
    return tmp_path


@pytest.mark.parametrize(("args", "left"), [
    ([], {"index.peek"}),
    (["toolchain"], {"posture.platform", "index.peek"}),
])
def test_saved_results_are_deleted(project: Path, args: list[str], left: set[str]) -> None:
    command = ["--config", str(project / "project.yml"), "posture", "invalidate", *args]
    result = CliRunner().invoke(cli, command)
    assert result.exit_code == 0, result.output
    assert "Invalidated" in result.output
    assert set(persistence.load_all_nodes(project)[0]) == left
    assert "Nothing to invalidate" in CliRunner().invoke(cli, command).output


def test_unknown_key(project: Path) -> None:
    result = CliRunner().invoke(
        cli, ["--config", str(project / "project.yml"), "posture", "invalidate", "nope"],
    )
    assert result.exit_code == 2
