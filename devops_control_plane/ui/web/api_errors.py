"""
Errors of the API as JSON, which the dashboard can show.

Without this, Flask answers with an HTML page and the dashboard only says that it isn't JSON.
"""

from __future__ import annotations

import logging

import yaml
from flask import Flask, Response, jsonify, request
from werkzeug.exceptions import HTTPException

from devops_control_plane.core.config.loader import ConfigError
from devops_control_plane.core.services.ledger.worktree import GitIdentityError, LedgerError

logger = logging.getLogger(__name__)


def install(app: Flask) -> None:
    @app.before_request
    def _refuse_other_json() -> tuple[Response, int] | None:
        """The routes read the fields of an object: anything else would make them fail."""
        if not request.path.startswith("/api/") or not request.is_json:
            return None
        body = request.get_json(silent=True)
        if body is None or isinstance(body, dict):
            return None
        return jsonify({"ok": False, "error": "The body must be a JSON object"}), 400

    @app.errorhandler(Exception)
    def _as_json(error: Exception) -> tuple[Response, int] | HTTPException:
        if isinstance(error, HTTPException):
            if not request.path.startswith("/api/") or error.code is None:
                return error
            return jsonify({"ok": False, "error": error.description or error.name}), error.code
        if not request.path.startswith("/api/"):
            raise error

        if isinstance(error, GitIdentityError):
            return jsonify({"ok": False, "needs": "git_identity", "error": str(error)}), 400
        if isinstance(error, (ConfigError, LedgerError)):
            return jsonify({"ok": False, "error": str(error)}), 400
        if isinstance(error, yaml.YAMLError):
            return jsonify({"ok": False, "error": f"Invalid YAML: {error}"}), 400
        logger.error("%s %s failed", request.method, request.path, exc_info=error)
        return jsonify({"ok": False, "error": f"{type(error).__name__}: {error}"}), 500
