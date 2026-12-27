"""
Password of the dashboard.

It belongs to the user, not to a project: it's kept, hashed, in the user's
configuration folder. A container can give it in an environment variable.
"""

from __future__ import annotations

import base64
import contextlib
import hashlib
import hmac
import json
import os
import secrets
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

ENV_VAR = "CONTROLPLANE_WEB_PASSWORD"
MIN_LENGTH = 8


class PasswordFileError(Exception):
    """There is a password, but its file can't be read."""


@dataclass(frozen=True)
class Password:
    """A password, as it's kept."""

    salt: bytes
    digest: bytes

    def matches(self, password: str) -> bool:
        return hmac.compare_digest(_hash(password, self.salt), self.digest)

    def signing_key(self) -> bytes:
        """Key for the sessions. It changes with the password, which ends them."""
        return hmac.digest(self.digest, b"dashboard session", "sha256")


def _hash(password: str, salt: bytes) -> bytes:
    # Parameters recommended by OWASP for scrypt, in 16 MB of memory
    return hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=5)


@lru_cache(maxsize=1)
def _from_environment(value: str) -> Password:
    # Always the same salt, so that sessions survive a restart of the server
    salt = b"controlplane web"
    return Password(salt, _hash(value, salt))


def _file() -> Path:
    folder = os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config"
    return Path(folder) / "controlplane" / "web-password.json"


def load() -> Password | None:
    """The password, or None if the dashboard has none.

    Raises:
        PasswordFileError: The file is damaged. The dashboard must stay closed.
    """
    if value := os.environ.get(ENV_VAR):
        return _from_environment(value)
    path = _file()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        password = Password(base64.b64decode(data["salt"]), base64.b64decode(data["digest"]))
    except FileNotFoundError:
        return None
    except (OSError, ValueError, KeyError, TypeError) as e:
        raise PasswordFileError(
            f"Can't read the password in {path}. Set it again: controlplane config password"
        ) from e
    if not password.salt or not password.digest:
        raise PasswordFileError(f"No password in {path}. Set it again: controlplane config password")
    return password


def save(password: str) -> None:
    """Set the password. Raises ValueError if it's too short."""
    if len(password) < MIN_LENGTH:
        raise ValueError(f"Too short: use at least {MIN_LENGTH} characters")
    salt = secrets.token_bytes(16)
    content = json.dumps({
        "salt": base64.b64encode(salt).decode(),
        "digest": base64.b64encode(_hash(password, salt)).decode(),
    })
    path = _file()
    path.parent.mkdir(parents=True, exist_ok=True)
    # Replaced in one step, and never readable by others
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    try:
        with contextlib.suppress(FileNotFoundError):
            temporary.unlink()
        descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(descriptor, "w", encoding="utf-8") as file:
            file.write(content)
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def remove() -> bool:
    """Remove the password. Returns whether there was one."""
    try:
        _file().unlink()
    except FileNotFoundError:
        return False
    return True
