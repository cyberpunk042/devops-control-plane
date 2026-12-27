"""The API answers in JSON when something is wrong, and stays in the project."""

from __future__ import annotations

from pathlib import Path

import pytest
from flask.testing import FlaskClient

from devops_control_plane.ui.web.server import create_app


@pytest.fixture
def root(tmp_path: Path) -> Path:
    root = tmp_path / "shop"
    root.mkdir()
    (root / "project.yml").write_text("name: shop\n", encoding="utf-8")
    (tmp_path / "outside.env").write_text("not a setting: private\n", encoding="utf-8")
    return root


@pytest.fixture
def client(root: Path) -> FlaskClient:
    return create_app(project_root=root, mock_mode=True).test_client()


@pytest.mark.parametrize("path", ["/api/artifacts/targets", "/api/pages/segments", "/api/scripts/list"])
def test_broken_project_file(client: FlaskClient, root: Path, path: str) -> None:
    (root / "project.yml").write_text("name: [shop\n", encoding="utf-8")
    response = client.get(path)
    assert response.status_code == 400
    assert "Invalid YAML" in response.get_json()["error"]


@pytest.mark.parametrize("body", ["[1]", '"text"', "3"])
def test_a_body_that_isnt_an_object(client: FlaskClient, body: str) -> None:
    response = client.post("/api/testing/run", data=body, content_type="application/json")
    assert response.status_code == 400
    assert "object" in response.get_json()["error"]


def test_unknown_routes(client: FlaskClient) -> None:
    assert client.get("/api/nothing").status_code == 404
    assert client.get("/api/nothing").get_json()["error"]
    page = client.get("/nothing")
    assert page.status_code == 404 and page.get_json(silent=True) is None


def test_unexpected_errors(client: FlaskClient, monkeypatch: pytest.MonkeyPatch) -> None:
    from devops_control_plane.core.services.env import ops

    def fail(*_: object, **__: object) -> None:
        raise RuntimeError("disk on fire")

    monkeypatch.setattr(ops, "env_validate", fail)
    monkeypatch.setattr("devops_control_plane.ui.web.routes.infra.env.env_ops.env_validate", fail)
    response = client.get("/api/infra/env/validate")
    assert response.status_code == 500
    assert response.get_json()["error"] == "RuntimeError: disk on fire"


@pytest.mark.parametrize("path", ["../outside.env", "/etc/hostname"])
def test_env_files_of_the_project_only(client: FlaskClient, path: str) -> None:
    response = client.get("/api/infra/env/validate", query_string={"file": path})
    assert response.status_code == 400
    assert "private" not in response.text


@pytest.mark.parametrize("path", ["../test_x.py", "/tmp/test_x.py", "--rootdir=/", 3])
def test_tests_of_the_project_only(client: FlaskClient, path: object) -> None:
    response = client.post("/api/testing/run", json={"file": path})
    assert response.status_code == 400
    assert "Not in the project" in response.get_json()["error"]


@pytest.mark.parametrize("name", ["page.html", "drawing.svg", "page.xhtml"])
def test_files_dont_open_as_the_dashboard(client: FlaskClient, root: Path, name: str) -> None:
    (root / "docs").mkdir()
    (root / "docs" / name).write_text("<script>alert(1)</script>", encoding="utf-8")
    response = client.get("/api/content/download", query_string={"path": f"docs/{name}"})
    assert response.status_code == 200
    assert response.headers["Content-Security-Policy"] == "sandbox"


def test_close_a_browser_that_isnt_ours(client: FlaskClient) -> None:
    assert client.post("/api/tab-mesh/close-browser", json={}).status_code == 400
    assert client.post("/api/tab-mesh/close-browser", json={"port": 9222}).status_code == 404


def test_close_one_browser(client: FlaskClient, monkeypatch: pytest.MonkeyPatch) -> None:
    from devops_control_plane.core.services.chrome import launcher

    closed: list[object] = []

    class Launcher:
        def get_instance(self, port: int) -> object:
            return f"browser {port}"

        def kill_instance(self, instance: object) -> bool:
            closed.append(instance)
            return True

    monkeypatch.setattr(launcher, "get_launcher", Launcher)
    assert client.post("/api/tab-mesh/close-browser", json={"port": 9222}).get_json() == {"ok": True}
    assert closed == ["browser 9222"]
