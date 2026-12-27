"""The dashboard's password."""

from __future__ import annotations

from pathlib import Path

import pytest
from click.testing import CliRunner
from flask import Flask
from flask.testing import FlaskClient

from devops_control_plane.core.services import web_password
from devops_control_plane.main import cli
from devops_control_plane.ui.web import login
from devops_control_plane.ui.web.server import create_app

PASSWORD = "correct horse"


@pytest.fixture()
def file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = tmp_path / "config" / "controlplane" / "web-password.json"
    monkeypatch.setattr(web_password, "_file", lambda: path)
    return path


@pytest.fixture()
def app(tmp_path: Path, file: Path) -> Flask:
    (tmp_path / "project.yml").write_text("name: shop\n")
    return create_app(project_root=tmp_path, mock_mode=True)


@pytest.fixture()
def client(app: Flask) -> FlaskClient:
    web_password.save(PASSWORD)
    return app.test_client()


def _log_in(client: FlaskClient, password: str = PASSWORD, **form: str) -> object:
    return client.post("/api/login", data={"password": password, **form})


def test_without_a_password_nothing_changes(app: Flask) -> None:
    assert app.test_client().get("/").status_code == 200


def test_every_route_is_closed(app: Flask, client: FlaskClient) -> None:
    opened = []
    for rule in app.url_map.iter_rules():
        path = rule.rule
        for argument in rule.arguments:
            path = path.replace(next(p for p in path.split("/") if f"{argument}>" in p or p == f"<{argument}>"), "1")
        for method in (rule.methods or set()) - {"OPTIONS", "HEAD"}:
            status = client.open(path, method=method).status_code
            if status != 401:
                opened.append((method, rule.rule, status))
    assert opened == [("GET", "/api/login", 303)]  # to the login page
    assert client.get("/no/such/page").status_code == 401


def test_log_in_and_out(client: FlaskClient) -> None:
    page = client.get("/")
    assert page.status_code == 401 and b'type="password"' in page.data
    assert client.get("/api/stacks").get_json()["needs"] == "login"

    response = _log_in(client)
    assert response.status_code == 303 and response.headers["Location"] == "/"
    cookie = response.headers["Set-Cookie"]
    assert "HttpOnly" in cookie and "SameSite=Lax" in cookie
    assert client.get("/api/stacks").status_code == 200
    assert b"Log out" in client.get("/").data

    client.post("/api/logout")
    assert client.get("/api/stacks").status_code == 401


def test_a_new_password_ends_the_sessions(client: FlaskClient) -> None:
    _log_in(client)
    web_password.save("another one")
    assert client.get("/api/stacks").status_code == 401


def test_a_restart_keeps_the_sessions(client: FlaskClient, tmp_path: Path) -> None:
    _log_in(client)
    session = client.get_cookie(login.COOKIE)
    assert session is not None
    other = create_app(project_root=tmp_path, mock_mode=True).test_client()
    other.set_cookie(login.COOKIE, session.value)
    assert other.get("/api/stacks").status_code == 200
    other.set_cookie(login.COOKIE, session.value + "x")
    assert other.get("/api/stacks").status_code == 401


def test_guessing_is_slowed_down(client: FlaskClient, monkeypatch: pytest.MonkeyPatch) -> None:
    for _ in range(login.FREE_TRIES):
        assert _log_in(client, "wrong").status_code == 401
    assert _log_in(client).status_code == 429
    assert client.get("/api/stacks", auth=("", PASSWORD)).status_code == 429
    # Others aren't blocked
    elsewhere = {"REMOTE_ADDR": "192.168.1.9"}
    form = {"password": PASSWORD}
    assert client.post("/api/login", data=form, environ_overrides=elsewhere).status_code == 303
    client.delete_cookie(login.COOKIE)
    monkeypatch.setattr(login, "WAIT", 0.0)
    assert _log_in(client).status_code == 303


def test_scripts_can_send_the_password(client: FlaskClient) -> None:
    assert client.get("/api/stacks", auth=("me", PASSWORD)).status_code == 200
    assert client.get("/api/stacks", auth=("me", "wrong")).status_code == 401


@pytest.mark.parametrize(("target", "goes_to"), [
    ("/pages/site/docs/?a=b", "/pages/site/docs/?a=b"),
    ("https://evil.example", "/"), ("//evil.example", "/"), ("/\\evil.example", "/"),
    ("/\t/evil.example", "/"), ("", "/"),
])
def test_the_login_stays_on_the_dashboard(client: FlaskClient, target: str, goes_to: str) -> None:
    assert _log_in(client, next=target).headers["Location"] == goes_to


def test_a_damaged_file_keeps_it_closed(client: FlaskClient, file: Path) -> None:
    for content in ("", "{}", "[]", '{"salt": "", "digest": ""}'):
        file.write_text(content)
        assert client.get("/").status_code == 503
        assert client.get("/api/stacks").status_code == 503
        assert _log_in(client).status_code == 503


def test_password_from_the_environment(client: FlaskClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(web_password.ENV_VAR, "from the container")
    assert _log_in(client).status_code == 401
    assert _log_in(client, "from the container").status_code == 303
    assert client.get("/api/stacks").status_code == 200


def test_set_and_remove_it_from_the_command_line(file: Path) -> None:
    def run(*args: str, answer: str = "") -> tuple[int, str]:
        result = CliRunner().invoke(cli, ["config", "password", *args], input=answer)
        return result.exit_code, result.output

    code, output = run(answer="short\nshort\n")
    assert code == 1 and "at least 8" in output and not file.exists()
    code, output = run(answer=f"{PASSWORD}\n{PASSWORD}\n")
    assert code == 0 and PASSWORD not in output
    assert file.stat().st_mode & 0o777 == 0o600 and PASSWORD not in file.read_text()
    password = web_password.load()
    assert password is not None and password.matches(PASSWORD) and not password.matches("x")
    assert run("--remove")[0] == 0 and web_password.load() is None


@pytest.mark.parametrize(("host", "local"), [
    ("127.0.0.1", True), ("::1", True), ("localhost", True),
    ("0.0.0.0", False), ("::", False), ("192.168.1.2", False), ("my-box", False),
])
def test_which_addresses_are_open_to_others(host: str, local: bool) -> None:
    assert login.is_this_computer(host) is local
