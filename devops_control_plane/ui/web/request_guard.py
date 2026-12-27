"""
Request guard — only the dashboard's own pages may use its API.

The dashboard can run commands, and a password is optional. Listening on 127.0.0.1 keeps
other computers out, but not other websites: a page open in the same browser
can send requests to it. Two checks, made before any route:

- Address. A website can point its own domain name at 127.0.0.1 and then read
  the answers as its own (DNS rebinding). Only this computer's names, IP
  addresses and the names in ``web.allowed_hosts`` are accepted.
- Origin. Browsers say which site a request comes from. Those from another site
  are refused, except to open the dashboard by following a link.

Programs such as curl don't send an origin, and are accepted.
"""

from __future__ import annotations

import ipaddress
import logging
from collections.abc import Iterable
from urllib.parse import urlsplit

from flask import Flask, Request, Response, jsonify, request

logger = logging.getLogger(__name__)


def install(app: Flask, allowed_hosts: Iterable[str] = ()) -> None:
    """Refuse requests from other sites. Install before anything else handles requests."""
    app.config["ALLOWED_HOSTS"] = {host.strip().lower() for host in allowed_hosts} - {""}

    @app.before_request
    def _refuse_other_sites() -> tuple[Response, int] | None:
        reason = _refusal(request, app.config["ALLOWED_HOSTS"])
        if reason is None:
            return None
        logger.warning("Refused %s %s: %s", request.method, request.path, reason)
        return jsonify({"ok": False, "error": reason}), 403

    @app.after_request
    def _refuse_framing(response: Response) -> Response:
        # A page that shows the dashboard in a frame could trick the user into clicking it
        response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        return response


def _refusal(req: Request, allowed_hosts: set[str]) -> str | None:
    """Why a request is refused, or None to accept it."""
    host = _hostname(req.host)
    if not _is_known(host, allowed_hosts):
        return (
            f"The dashboard doesn't answer to the name '{host}'. "
            "If it's yours, add it to web.allowed_hosts in project.yml and restart."
        )

    refusal = "Request from another site refused."
    site = req.headers.get("Sec-Fetch-Site")
    if site in ("same-origin", "none"):  # "none": typed address or bookmark
        return None
    if site is not None:
        opens_dashboard = (
            req.method == "GET"
            and req.headers.get("Sec-Fetch-Mode") == "navigate"
            and req.headers.get("Sec-Fetch-Dest") == "document"
            and not req.path.startswith("/api/")
        )
        return None if opens_dashboard else refusal

    # Browsers leave Sec-Fetch-Site out over plain HTTP, except to this computer
    origin = req.headers.get("Origin")
    if origin is None:
        return None
    # A reverse proxy can change Host, so a name allowed in project.yml is enough
    same = urlsplit(origin).netloc.lower() == req.host.lower()
    return None if same or _hostname(urlsplit(origin).netloc) in allowed_hosts else refusal


def _hostname(netloc: str) -> str:
    try:
        return (urlsplit(f"//{netloc}").hostname or "").rstrip(".")
    except ValueError:
        return ""


def _is_known(host: str, allowed_hosts: set[str]) -> bool:
    if host == "localhost" or host.endswith(".localhost") or host in allowed_hosts:
        return True
    try:
        ipaddress.ip_address(host)
    except ValueError:
        return False
    return True  # DNS rebinding needs a name
