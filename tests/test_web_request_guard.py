"""Other websites can't use the dashboard."""

from __future__ import annotations

from pathlib import Path

import pytest
from flask.testing import FlaskClient

from devops_control_plane.ui.web.server import create_app


@pytest.fixture
def client(tmp_path: Path) -> FlaskClient:
    (tmp_path / "project.yml").write_text(
        "name: shop\nweb:\n  allowed_hosts: [Dash.Example.com]\n", encoding="utf-8",
    )
    (tmp_path / ".env").write_text("TOKEN=secret-value\n", encoding="utf-8")
    return create_app(project_root=tmp_path, mock_mode=True).test_client()


READ = "/api/vault/keys?path=.env"
CROSS = {"Sec-Fetch-Site": "cross-site"}
LINK = {**CROSS, "Sec-Fetch-Mode": "navigate", "Sec-Fetch-Dest": "document"}


@pytest.mark.parametrize("host", [
    "localhost", "localhost:8000", "app.localhost:8000", "127.0.0.1:8000", "[::1]:8000",
    "192.168.1.20:8000", "dash.example.com", "DASH.example.com:8000",
])
def test_known_addresses(client: FlaskClient, host: str) -> None:
    assert client.get(READ, headers={"Host": host}).status_code == 200


@pytest.mark.parametrize("host", [
    "evil.example", "evil.example:8000", "localhost.evil.example", "127.0.0.1.evil.example",
    "x.dash.example.com", "[bad", "a@evil.example",
])
def test_unknown_names_cant_read(client: FlaskClient, host: str) -> None:
    response = client.get(READ, headers={"Host": host})
    assert response.status_code in (400, 403)
    assert b"secret-value" not in response.data


def test_refusal_says_how_to_allow_the_name(client: FlaskClient) -> None:
    error = client.get("/", headers={"Host": "my-box:8000"}).get_json()["error"]
    assert "'my-box'" in error and "web.allowed_hosts" in error


@pytest.mark.parametrize("headers", [
    CROSS,
    {"Sec-Fetch-Site": "same-site"},  # another port of this computer
    LINK,  # a form sent as a navigation
    {"Origin": "https://evil.example"},
    {"Origin": "http://localhost:3000"},
    {"Origin": "null"},
])
def test_other_sites_cant_act(client: FlaskClient, headers: dict[str, str]) -> None:
    response = client.post(
        "/api/artifacts/targets", headers=headers,
        data='{"name": "x", "builder": "script", "build_cmd": "id"}',
    )
    assert response.status_code == 403
    root = Path(client.application.config["PROJECT_ROOT"])
    assert "artifacts" not in (root / "project.yml").read_text(encoding="utf-8")


@pytest.mark.parametrize("headers", [
    {},  # curl
    {"Sec-Fetch-Site": "same-origin", "Origin": "http://localhost"},
    {"Origin": "http://localhost"},
    {"Origin": "https://dash.example.com"},  # reverse proxy that changes Host
])
def test_own_pages_can_act(client: FlaskClient, headers: dict[str, str]) -> None:
    response = client.post("/api/artifacts/targets", headers=headers, json={"name": "x"})
    assert response.status_code == 200


@pytest.mark.parametrize(("path", "headers", "status"), [
    ("/", LINK, 200),
    ("/", {"Sec-Fetch-Site": "none", "Sec-Fetch-Mode": "navigate"}, 200),
    ("/", CROSS, 403),  # <script src>
    ("/", {**LINK, "Sec-Fetch-Dest": "iframe"}, 403),
    (READ, LINK, 403),
])
def test_links_from_other_sites_only_open_pages(
    client: FlaskClient, path: str, headers: dict[str, str], status: int,
) -> None:
    assert client.get(path, headers=headers).status_code == status


def test_every_route_that_acts_is_under_api(client: FlaskClient) -> None:
    """Links from other sites may open anything outside /api/."""
    rules = client.application.url_map.iter_rules()
    outside = {r.rule for r in rules if not r.rule.startswith("/api/")}
    assert not [r for r in client.application.url_map.iter_rules()
                if r.rule in outside and (r.methods or set()) - {"GET", "HEAD", "OPTIONS"}]


def test_other_sites_cant_frame_the_dashboard(client: FlaskClient) -> None:
    assert client.get("/").headers["X-Frame-Options"] == "SAMEORIGIN"
