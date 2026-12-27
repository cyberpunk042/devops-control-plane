"""
Login — asks for the password of the dashboard, if there is one.

Checked before every route, so a new one is protected without doing anything.
The browser keeps a signed cookie. Its key comes from the password: changing it
ends every session, and restarting the server ends none.

Scripts can send the password with each request: ``curl -u :password``.
"""

from __future__ import annotations

import ipaddress
import logging
import threading
import time

from flask import (
    Flask,
    Request,
    Response,
    jsonify,
    make_response,
    redirect,
    render_template,
    request,
)
from itsdangerous import BadData, URLSafeTimedSerializer

from devops_control_plane.core.services import web_password
from devops_control_plane.core.services.web_password import Password, PasswordFileError

logger = logging.getLogger(__name__)

COOKIE = "controlplane_session"
MAX_AGE = 30 * 24 * 3600
FREE_TRIES = 5
WAIT = 30.0


class _Tries:
    """Slows down whoever guesses passwords, by address."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._wrong: dict[str, tuple[int, float]] = {}  # address → (wrong tries, last one)

    def check(self, address: str, password: Password, given: str) -> tuple[bool, float]:
        """Returns whether the password is right, and the seconds to wait if it wasn't tried."""
        # One at a time: many at once would get more tries, and all the memory
        with self._lock:
            now = time.monotonic()
            self._wrong = {a: w for a, w in self._wrong.items() if now - w[1] < WAIT}
            count, _ = self._wrong.get(address, (0, 0.0))
            if count >= FREE_TRIES:
                return False, WAIT - (now - self._wrong[address][1])
            if password.matches(given):
                self._wrong.pop(address, None)
                return True, 0
            self._wrong[address] = (count + 1, now)
            logger.warning("Wrong dashboard password from %s", address)
            return False, 0


def is_on() -> bool:
    """Whether the dashboard asks for a password."""
    try:
        return web_password.load() is not None
    except PasswordFileError:
        return True


def is_this_computer(host: str) -> bool:
    """Whether a server listening on this address can only be reached from this computer."""
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def install(app: Flask) -> None:
    """Ask for the password. Install after the request guard, before anything else."""
    tries = _Tries()

    @app.context_processor
    def _login_state() -> dict[str, bool]:
        return {"login_is_on": is_on()}

    @app.before_request
    def _ask_password() -> Response | None:
        try:
            password = web_password.load()
        except PasswordFileError as e:
            logger.error("%s", e)
            return _refuse(request, str(e), 503)
        if password is None or _has_session(request, password):
            return None
        if request.endpoint == "login":
            return None
        given = request.authorization
        if given is not None and given.type == "basic":
            right, wait = tries.check(request.remote_addr or "", password, given.password or "")
            return None if right else _refuse(request, *_wrong(wait))
        return _refuse(request, "", 401)

    @app.route("/api/login", methods=["GET", "POST"], endpoint="login")
    def _log_in() -> Response:
        if request.method != "POST":  # reloaded after a wrong password
            return make_response(redirect("/", 303))
        target = _local(request.form.get("next", "/"))
        password = web_password.load()
        if password is None:
            return make_response(redirect(target, 303))
        given = request.form.get("password", "")
        right, wait = tries.check(request.remote_addr or "", password, given)
        if not right:
            return _page(target, *_wrong(wait))
        response = make_response(redirect(target, 303))
        response.set_cookie(
            COOKIE, _serializer(password).dumps("in"), max_age=MAX_AGE,
            httponly=True, samesite="Lax", secure=request.is_secure,
        )
        return response

    @app.post("/api/logout")
    def _log_out() -> Response:
        response = make_response(redirect("/", 303))
        response.delete_cookie(COOKIE, httponly=True, samesite="Lax")
        return response


def _serializer(password: Password) -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(password.signing_key(), salt="controlplane login")


def _has_session(req: Request, password: Password) -> bool:
    try:
        _serializer(password).loads(req.cookies.get(COOKIE, ""), max_age=MAX_AGE)
    except BadData:
        return False
    return True


def _wrong(wait: float) -> tuple[str, int]:
    if wait > 0:
        return f"Too many wrong passwords. Try again in {int(wait) + 1} seconds.", 429
    return "Wrong password.", 401


def _local(target: str) -> str:
    """An address of this dashboard: the login must not lead to another site."""
    # Browsers read \ as /, and drop control characters
    safe = target.startswith("/") and not target.startswith("//") and "\\" not in target
    return target if safe and target.isprintable() else "/"


def _refuse(req: Request, message: str, status: int) -> Response:
    if req.path.startswith("/api/") or req.method not in ("GET", "HEAD"):
        error = message or "Log in to the dashboard first."
        return make_response(jsonify({"ok": False, "error": error, "needs": "login"}), status)
    query = req.query_string.decode("utf-8", "replace")
    return _page(f"{req.path}?{query}" if query else req.path, message, status)


def _page(target: str, message: str, status: int) -> Response:
    html = render_template("login.html", next=_local(target), message=message)
    response = make_response(html, status)
    response.headers["Cache-Control"] = "no-store"
    return response
