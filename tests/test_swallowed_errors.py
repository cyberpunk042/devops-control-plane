"""Regression tests for calls that failed inside a broad ``except``.

Each of these called something that does not exist, or with arguments it does
not take. The error was swallowed, so the feature silently did nothing. The
type checker found them.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest


@pytest.fixture
def mediator(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """A real mediator over a small tree, installed as the process singleton."""
    from devops_control_plane.core.services.events.store import EventStore
    from devops_control_plane.core.services.mediator import core
    from devops_control_plane.core.services.mediator.tree import DataTree, TreeRegistration

    tree = DataTree()
    for path in (
        "timeline.source.chat", "timeline.data",
        "catalog.tools", "catalog.builders", "detect.wizard",
    ):
        tree.register(TreeRegistration(path=path, resolver=lambda: "fresh"))
    m = core.QueryMediator(tree, tmp_path)
    m.set_event_store(EventStore(tmp_path / "events"))
    monkeypatch.setattr("devops_control_plane.core.services.mediator.get_mediator", lambda: m)
    return m


def _cached(m, path: str) -> bool:
    return m.peek(path) is not None


def test_emit_event_invalidates_the_timeline(mediator) -> None:
    from devops_control_plane.core.services.events.emit import emit_event

    mediator.put("timeline.data", "old")
    emit_event("test.done", summary="done", invalidate_timeline=False)
    assert _cached(mediator, "timeline.data")
    emit_event("test.done", summary="done")
    assert not _cached(mediator, "timeline.data")


def test_tool_install_invalidates_the_catalogues(mediator) -> None:
    from devops_control_plane.ui.web.helpers import bust_tool_caches

    paths = ("catalog.tools", "catalog.builders", "detect.wizard")
    for path in paths:
        mediator.put(path, "old")
    bust_tool_caches()
    assert [p for p in paths if _cached(mediator, p)] == []


def test_streamed_page_build_completes(tmp_path: Path, mediator) -> None:
    from devops_control_plane.core.services.pages_builders import SegmentConfig
    from devops_control_plane.core.services.pages_engine import add_segment, build_segment_stream

    (tmp_path / "project.yml").write_text("version: 1\nname: demo\n", encoding="utf-8")
    (tmp_path / "site").mkdir()
    (tmp_path / "site/index.html").write_text("hi", encoding="utf-8")
    add_segment(tmp_path, SegmentConfig(name="docs", source="site", builder="raw", path="/docs"))

    events = list(build_segment_stream(tmp_path, "docs"))

    assert events[0]["type"] == "pipeline_start"
    assert events[-1]["type"] == "pipeline_done"
    assert events[-1]["ok"] is True
    recorded = [e.type for e in mediator._event_store.all_events()]
    assert "pages.build.started" in recorded
    assert "pages.build.completed" in recorded


_SHUTDOWN = """
import os, signal, sys
from pathlib import Path
from devops_control_plane.core.context import set_project_root
from devops_control_plane.core.services import server_lifecycle, vault
root = Path(sys.argv[1])
set_project_root(root)
vault.register_passphrase("correct horse", root / ".env")
server_lifecycle.install_signal_handlers()
os.kill(os.getpid(), signal.SIGTERM)
"""


def test_shutdown_locks_the_vault(tmp_path: Path) -> None:
    (tmp_path / ".env").write_text("TOKEN=secret\n", encoding="utf-8")
    repo = Path(__file__).resolve().parent.parent
    done = subprocess.run(
        [sys.executable, "-c", _SHUTDOWN, str(tmp_path)],
        cwd=repo, capture_output=True, text=True, timeout=60,
    )
    assert done.returncode == 0, done.stderr
    assert not (tmp_path / ".env").exists()
    vault_file = tmp_path / ".env.vault"
    assert vault_file.is_file()
    assert "secret" not in vault_file.read_text(encoding="utf-8")


def test_bridge_kill_ends_a_running_bridge(monkeypatch: pytest.MonkeyPatch) -> None:
    from devops_control_plane.core.services.wsl_transport import ps_bridge

    monkeypatch.setattr(ps_bridge, "_bridge_process", None)
    assert ps_bridge.bridge_kill() is False

    process = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    monkeypatch.setattr(ps_bridge, "_bridge_process", process)
    assert ps_bridge.bridge_kill() is True
    assert process.wait(timeout=10) != 0


@pytest.mark.parametrize("action", ["cancel", "archive"])
def test_install_plan_routes(action: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from devops_control_plane.core.services.tool_install.execution import plan_state
    from devops_control_plane.ui.web.server import create_app

    monkeypatch.setattr(plan_state, "_plan_state_dir", lambda: tmp_path)
    plan_state.save_plan_state({"plan_id": "p1", "status": "paused"})
    client = create_app(project_root=tmp_path).test_client()

    url = f"/api/audit/install-plan/{action}"
    assert client.post(url, json={"plan_id": "p1"}).status_code == 200
    assert client.post(url, json={"plan_id": "missing"}).status_code == 404


@pytest.mark.parametrize("done", [False, True])
def test_isolated_tests_wait_for_the_code_fixes(done: bool, tmp_path: Path) -> None:
    from devops_control_plane.core.services.module_upgrade.automation.test_env import (
        handle_run_isolated_tests,
    )

    (tmp_path / "project.yml").write_text(
        "version: 1\nname: demo\nmodules:\n"
        "  - name: api\n    path: api\n    version_plan:\n      target: '3.12'\n"
        "      checklist:\n        - id: 'fix_compat_auto__ab12cd34:0'\n"
        f"          label: Fix\n          done: {str(done).lower()}\n",
        encoding="utf-8",
    )
    ctx = SimpleNamespace(
        project_root=tmp_path, module_name="api", module_path="api", target_floor="3.12",
    )
    error = handle_run_isolated_tests(ctx, "execute")["error"]
    assert ("Code fixes haven't been applied" in error) is not done


def test_security_gitignore_uses_the_detected_stacks(tmp_path: Path) -> None:
    from devops_control_plane.ui.cli.security import _detect_stack_names

    (tmp_path / "project.yml").write_text(
        "version: 1\nname: demo\nmodules:\n  - name: api\n    path: api\n    stack: python\n",
        encoding="utf-8",
    )
    (tmp_path / "api").mkdir()
    (tmp_path / "api/pyproject.toml").write_text("[project]\nname='api'\n", encoding="utf-8")
    # python, python-django, … — the .gitignore catalogue goes by the base name
    assert {name.split("-")[0] for name in _detect_stack_names(tmp_path)} == {"python"}


def test_flowchart_arrow_is_text() -> None:
    from devops_control_plane.core.data.script_templates.lib import mermaid_generator as mg

    assert {type(mg._flowchart_arrow(r)) for r in mg.RelationType} == {str}


def test_index_delta_reaches_the_timeline() -> None:
    from devops_control_plane.core.services.events.enrichment import compute_delta, extract_summary
    from devops_control_plane.core.services.mediator.registrations.index import ScanDelta

    delta = ScanDelta(added=["a", "b"], removed=["c"], modified=[], timestamp=0.0)
    unchanged = ScanDelta(added=[], removed=[], modified=[], timestamp=0.0)

    assert extract_summary("index.delta", delta) == "2 added, 1 removed, 0 modified"
    assert compute_delta("index.delta", delta, SimpleNamespace(data=unchanged)) == {
        "added": 2, "removed": 1, "modified": 0,
    }
    assert extract_summary("index.delta", unchanged) == "no file changes"
    assert compute_delta("index.delta", unchanged, SimpleNamespace(data=delta)) is None


def test_rust_impl_for_a_reference_does_not_break_the_outline() -> None:
    from devops_control_plane.core.services.content.outline import RustOutlineStrategy

    source = "impl &Foo {\n}\nimpl Bar {\n    fn run() {}\n}\nstruct Baz;\n"
    names = [n["text"] for n in RustOutlineStrategy().extract(source, "a.rs")]
    assert "impl Bar" in names
    assert "Baz" in names


def test_compose_port_without_a_published_port(tmp_path: Path) -> None:
    from devops_control_plane.core.services.docker.detect import _parse_compose_service_details

    compose = tmp_path / "compose.yml"
    compose.write_text(
        "services:\n  web:\n    image: nginx\n    ports:\n"
        "      - target: 80\n        published:\n"
    )
    (service,) = _parse_compose_service_details(compose)
    assert [(p["host"], p["container"]) for p in service["ports"]] == [(80, 80)]
