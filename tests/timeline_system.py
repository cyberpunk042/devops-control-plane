"""
Shared builder for the event-sourcing and timeline integration tests.

Runs the REAL mediator over a small, throw-away project: every node is
computed inside one correlated index cycle, then ``timeline.data`` is
resolved from the event store plus the git and chat adapters.

The project is generated, never this repository: the timeline shows git
history and chat threads, and neither may depend on how the checkout was
cloned (shallow, squashed) or on what the developer's machine contains.
"""

from __future__ import annotations

import subprocess
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from devops_control_plane.core.services.events.models import Event
from devops_control_plane.core.services.events.store import EventStore

COMMIT_COUNT = 120

_FILES = {
    "README.md": "# Demo\n\nSee `src/app.py`.\n",
    "project.yml": "name: demo\nmodules:\n- name: app\n  path: src\n",
    "pyproject.toml": "[project]\nname = 'demo'\nversion = '0.1.0'\n",
    "src/app.py": "def main() -> int:\n    return 0\n",
    "tests/test_app.py": "def test_main():\n    assert True\n",
    "docs/guide.md": "# Guide\n",
    "Dockerfile": "FROM python:3.12-slim\nCOPY . .\n",
    ".gitignore": ".state/\n.ledger/\n",
}


def _git(root: Path, *args: str, stdin: str | None = None) -> None:
    subprocess.run(
        ["git", "-C", str(root), *args],
        input=stdin, text=True, capture_output=True, check=True,
    )


def make_project(root: Path) -> Path:
    """Create a git project with history, source files and one chat thread."""
    from devops_control_plane.core.services.chat.chat_ops import create_thread, send_message

    root.mkdir(parents=True)
    _git(root, "init", "-b", "main")
    _git(root, "config", "user.name", "Timeline Tester")
    _git(root, "config", "user.email", "timeline@example.com")
    _git(root, "config", "commit.gpgsign", "false")

    start = int(time.time()) - COMMIT_COUNT * 3600
    stream = []
    for i in range(COMMIT_COUNT):
        message = f"feat: change {i}"
        who = f"Timeline Tester <timeline@example.com> {start + i * 3600} +0000"
        stream.append(
            f"commit refs/heads/main\ncommitter {who}\n"
            f"data {len(message)}\n{message}\n"
            f"M 100644 inline history.txt\ndata {len(str(i))}\n{i}\n"
        )
    _git(root, "fast-import", "--quiet", stdin="".join(stream))
    _git(root, "reset", "--hard", "main")

    for name, content in _FILES.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
    _git(root, "add", "-A")
    _git(root, "commit", "-m", "chore: project files")

    thread = create_thread(root, "Release planning")
    send_message(root, "Shall we ship?", thread_id=thread.thread_id)
    send_message(root, "Yes.", thread_id=thread.thread_id)
    return root


def build_system(
    root: Path,
    *,
    route_operations: Callable[[EventStore], None] | None = None,
) -> dict[str, Any]:
    """Run one full index cycle in *root* and resolve the timeline."""
    from devops_control_plane.core.services.events.correlation import (
        clear_correlation,
        set_correlation,
    )
    from devops_control_plane.core.services.mediator.core import QueryMediator
    from devops_control_plane.core.services.mediator.registrations import register_all
    from devops_control_plane.core.services.mediator.tree import DataTree

    mediator = QueryMediator(DataTree(), root)
    register_all(mediator)

    store = mediator._event_store
    cycle_id = f"cycle-test-{int(time.time())}"
    computed: list[str] = []
    failed: dict[str, str] = {}

    store.append(Event(
        id="", ts=time.time(), type="index.cycle.started",
        correlation_id=cycle_id, source="watcher",
        summary="Test cycle started",
    ))
    set_correlation(cycle_id)
    try:
        for path in sorted(mediator.tree.all_paths()):
            if path.startswith("timeline."):
                continue
            try:
                mediator.get(path, force=True)
                computed.append(path)
            except Exception as exc:  # reported through "failed"
                failed[path] = f"{type(exc).__name__}: {exc}"
    finally:
        clear_correlation()
    store.append(Event(
        id="", ts=time.time(), type="index.cycle.completed",
        correlation_id=cycle_id, source="watcher",
        summary=f"Test cycle: {len(computed)} nodes",
    ))

    if route_operations is not None:
        route_operations(store)

    data = mediator.get("timeline.data", force=True)["data"]
    return {
        "store": store,
        "mediator": mediator,
        "cycle_id": cycle_id,
        "computed": computed,
        "failed": failed,
        "entries": data["entries"],
        "chains": data["chains"],
        "facets": data["facets"],
        "calendar": data["calendar"],
        "by_adapter": data["facets"].get("by_adapter", {}),
    }
