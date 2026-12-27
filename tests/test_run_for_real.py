"""Real runs: what a simulation never showed."""

from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path

import pytest
from click.testing import CliRunner
from flask.testing import FlaskClient

from devops_control_plane.adapters.base import ExecutionContext
from devops_control_plane.adapters.shell.command import ShellCommandAdapter
from devops_control_plane.core.models.action import Action
from devops_control_plane.main import cli
from devops_control_plane.ui.web.server import create_app


@pytest.fixture()
def root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Two Go modules, one without its stack in project.yml, and a pretend `go`."""
    for name in ("api", "jobs"):
        (tmp_path / name).mkdir()
        (tmp_path / name / "go.mod").write_text("module x\n")
    (tmp_path / "project.yml").write_text(
        "name: shop\nmodules:\n  - {name: api, path: api, stack: go-gin}\n  - {name: jobs, path: jobs}\n",
    )
    (tmp_path / "bin").mkdir()
    go = tmp_path / "bin" / "go"
    go.write_text(
        "#!/bin/sh\n"
        'echo "$* in $(basename "$PWD")"\n'
        "[ -e slow ] && sleep 3\n"
        "if [ -e broken ]; then echo the-reason; exit 3; fi\n"
        "touch done\n",
    )
    go.chmod(0o755)
    monkeypatch.setenv("PATH", f"{tmp_path / 'bin'}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.chdir(tmp_path)
    return tmp_path


@pytest.fixture()
def client(root: Path) -> FlaskClient:
    return create_app(project_root=root, config_path=root / "project.yml").test_client()


def _run(client: FlaskClient, capability: str, **options: object) -> tuple[int, dict]:
    response = client.post("/api/run", json={"capability": capability, **options})
    return response.status_code, response.get_json()


def test_the_dashboard_runs_the_commands(client: FlaskClient, root: Path) -> None:
    (root / "jobs" / "broken").touch()
    status, data = _run(client, "test")
    assert status == 200
    assert (root / "api" / "done").exists()
    api, jobs = data["report"]["receipts"]
    assert (api["module_name"], api["status"]) == ("api", "ok") and "in api" in api["output"]
    assert (jobs["module_name"], jobs["status"]) == ("jobs", "failed")
    assert "the-reason" in jobs["details"]


def test_a_preview_runs_and_remembers_nothing(client: FlaskClient, root: Path) -> None:
    status, data = _run(client, "test", dry_run=True)
    assert status == 200 and data["report"]["skipped"] == 2
    assert not (root / "api" / "done").exists()
    assert not client.get("/api/status").get_json()["state"]["last_operation"]["operation_id"]


def test_mock_server_only_simulates(root: Path) -> None:
    app = create_app(project_root=root, config_path=root / "project.yml", mock_mode=True)
    client = app.test_client()
    assert _run(client, "test")[1]["report"]["succeeded"] == 2
    assert not (root / "api" / "done").exists()
    assert "RUN_IS_MOCK = true" in client.get("/").get_data(as_text=True)


def test_capabilities_include_detected_stacks(client: FlaskClient) -> None:
    capabilities = client.get("/api/capabilities").get_json()
    assert [m["module"] for m in capabilities["test"]["modules"]] == ["api", "jobs"]
    assert capabilities["serve"]["interactive"] and not capabilities["test"]["interactive"]


def test_a_server_needs_a_terminal(client: FlaskClient, root: Path) -> None:
    status, data = _run(client, "serve")
    assert status == 400 and "controlplane run serve -m api" in data["error"]
    assert _run(client, "serve", dry_run=True)[0] == 200
    assert not (root / "api" / "done").exists()


def test_one_run_at_a_time(client: FlaskClient, root: Path) -> None:
    (root / "api" / "slow").touch()
    first: list[int] = []
    other = client.application.test_client()
    thread = threading.Thread(target=lambda: first.append(_run(other, "test", modules=["api"])[0]))
    thread.start()
    time.sleep(1)
    status, data = _run(client, "test")
    assert status == 409 and "still running" in data["error"]
    assert _run(client, "test", dry_run=True)[0] == 200  # a preview disturbs nothing
    thread.join()
    assert first == [200]
    assert _run(client, "test", modules=["jobs"])[0] == 200


def test_unknown_module() -> None:
    result = CliRunner().invoke(cli, ["run", "test", "-m", "nope", "--json"])
    assert result.exit_code == 1
    assert "error" in json.loads(result.output)


def test_unknown_module_is_named(root: Path) -> None:
    result = CliRunner().invoke(cli, ["run", "test", "-m", "api", "-m", "nope"])
    assert result.exit_code == 1 and "Unknown module: nope. In project.yml: api, jobs" in result.output
    assert not (root / "api" / "done").exists()


def test_a_command_out_of_time_leaves_nothing_running(tmp_path: Path) -> None:
    command = "(sleep 2; touch late) & sleep 30"
    action = Action(id="x", adapter="shell", params={"command": command, "timeout": 0.5})
    receipt = ShellCommandAdapter().execute(ExecutionContext(action=action, project_root=str(tmp_path)))
    assert receipt.failed and "Stopped after" in (receipt.error or "")
    time.sleep(2.5)
    assert not (tmp_path / "late").exists()


def test_the_time_limit_can_change(client: FlaskClient, root: Path) -> None:
    (root / "api" / "slow").touch()
    runner = CliRunner()
    late = runner.invoke(cli, ["run", "test", "-m", "api", "--timeout", "1"])
    assert late.exit_code == 1 and "run.timeout" in late.output

    config = root / "project.yml"
    config.write_text(config.read_text() + "run: {timeout: 1}\n")
    receipt = _run(client, "test", modules=["api"])[1]["report"]["receipts"][0]
    assert receipt["status"] == "failed" and "Stopped after 1s" in receipt["error"]
    # The command line goes before the project, and 0 is no limit
    assert runner.invoke(cli, ["run", "test", "-m", "api", "--timeout", "0"]).exit_code == 0
    assert (root / "api" / "done").exists()


def test_a_wrong_time_limit_is_refused(root: Path) -> None:
    config = root / "project.yml"
    config.write_text(config.read_text() + "run: {timeout: -5}\n")
    assert CliRunner().invoke(cli, ["config", "check"]).exit_code == 1
