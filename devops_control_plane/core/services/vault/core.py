"""
Secrets Vault — encrypt/decrypt secret files at rest.

When locked, plaintext secret files (e.g. .env) are encrypted into
*.vault using AES-256-GCM with PBKDF2 key derivation from a
user-chosen passphrase.  The plaintext is securely overwritten and
deleted.

When unlocked, the vault file is decrypted back and the encrypted
version is deleted.  The passphrase is held in memory for auto-lock.

Ported from: continuity-orchestrator/src/admin/vault.py
Adapted for: devops-control-plane (generalized — any secret file, not
only .env).

Features:
  - AES-256-GCM encryption with PBKDF2-SHA256 key derivation
  - Auto-lock after configurable inactivity (default: 30 min)
  - Rate limiting with exponential backoff on failed unlock attempts
  - Secure delete (3-pass random overwrite before unlink)
  - Export/import portable encrypted backups
  - Session passphrase management (thread-safe)
"""

from __future__ import annotations

import base64
import contextlib
import json
import logging
import os
import time
from pathlib import Path
from threading import Lock as ThreadLock, Timer
from typing import Any

from devops_control_plane.core.services.audit_helpers import make_auditor
from devops_control_plane.core.services.git.ignore import ensure_ignored

logger = logging.getLogger(__name__)


_audit = make_auditor("vault")

# ── Crypto constants ─────────────────────────────────────────────────
KDF_ITERATIONS = 100_000
SALT_BYTES = 16
IV_BYTES = 12
KEY_BYTES = 32
TAG_BYTES = 16

VAULT_SUFFIX = ".vault"

# ── In-memory session state ──────────────────────────────────────────
# Passphrases are stored per-env-file so each vault can have its own
# password.  .env holds another environment after a switch, so its key
# also has the name of the environment (see _pp_key).
_session_passphrases: dict[tuple[str, str], str] = {}
_auto_lock_timer: Timer | None = None
_auto_lock_minutes: int = 30
_lock = ThreadLock()


def _pp_key(path: Path) -> tuple[str, str]:
    """Canonical dict key for a secret-file path.

    The second part is the active environment for ``.env``, else empty. It is
    read from disk each time: another process can switch the environment.
    """
    from devops_control_plane.core.services.vault.env_ops import read_active_env

    path = path.resolve()
    return str(path), read_active_env(path.parent) if path.name == ".env" else ""


def _file_for_key(key: tuple[str, str]) -> Path | None:
    """Where the contents protected by a stored passphrase are now."""
    path, env = Path(key[0]), key[1]
    if _pp_key(path) == key:
        return path
    # Switched since: the contents were saved under the environment's name
    return path.with_name(f".env.{env}") if env else None


def _set_passphrase(secret_path: Path, passphrase: str | None) -> None:
    """Store or forget (None) the passphrase of a file."""
    path = secret_path.resolve()
    with _lock:
        if path.name.startswith(".env."):
            # Forget the one this environment had in .env before a switch
            dotenv, env = path.with_name(".env"), path.name.removeprefix(".env.")
            if _pp_key(dotenv)[1] != env:
                _session_passphrases.pop((str(dotenv), env), None)
        if passphrase is None:
            _session_passphrases.pop(_pp_key(path), None)
        else:
            _session_passphrases[_pp_key(path)] = passphrase


def name_passphrase(env_path: Path, env: str) -> None:
    """Tie the passphrase of an unnamed .env to the environment it turned out to be."""
    path = str(env_path.resolve())
    with _lock:
        passphrase = _session_passphrases.pop((path, ""), None)
        if passphrase is not None:
            _session_passphrases[(path, env)] = passphrase


def get_passphrase(secret_path: Path) -> str | None:
    """Return the session passphrase for *secret_path*, or None."""
    return _session_passphrases.get(_pp_key(secret_path))


def has_any_passphrase() -> bool:
    """True if at least one vault passphrase is held in memory."""
    return bool(_session_passphrases)

# ── Rate limiting state ──────────────────────────────────────────────
_failed_attempts: int = 0
_last_failed_time: float = 0
_RATE_LIMIT_TIERS = [
    # (max_attempts, lockout_seconds)
    (3, 30),       # After 3 fails: 30s lockout
    (6, 300),      # After 6 fails: 5min lockout
    (10, 900),     # After 10 fails: 15min lockout
]

# ── Exportable vault format ──────────────────────────────────────────
EXPORT_FORMAT = "dcp-vault-export-v1"
EXPORT_KDF_ITERATIONS = 600_000  # Higher for offline attacks


# ═══════════════════════════════════════════════════════════════════════
#  Internal helpers
# ═══════════════════════════════════════════════════════════════════════

def _derive_key(passphrase: str, salt: bytes) -> bytes:
    """Derive AES-256 key from passphrase using PBKDF2-SHA256."""
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

    kdf = PBKDF2HMAC(
        algorithm=hashes.SHA256(),
        length=KEY_BYTES,
        salt=salt,
        iterations=KDF_ITERATIONS,
    )
    return kdf.derive(passphrase.encode("utf-8"))


def _vault_path_for(secret_path: Path) -> Path:
    """Return the vault file path for a given secret file."""
    return secret_path.with_suffix(secret_path.suffix + VAULT_SUFFIX)


# ── Rate limiting ────────────────────────────────────────────────────

def _check_rate_limit() -> dict | None:
    """Check if unlock attempts are rate-limited.

    Returns:
        None if allowed, or dict with error info if blocked.
    """
    if _failed_attempts == 0:
        return None

    lockout_seconds = 0
    for max_attempts, seconds in _RATE_LIMIT_TIERS:
        if _failed_attempts >= max_attempts:
            lockout_seconds = seconds

    if lockout_seconds == 0:
        return None

    elapsed = time.time() - _last_failed_time
    remaining = lockout_seconds - elapsed

    if remaining > 0:
        return {
            "error": f"Too many failed attempts. Try again in {int(remaining)}s.",
            "retry_after": int(remaining),
            "attempts": _failed_attempts,
        }

    return None


def _record_failed_attempt() -> None:
    global _failed_attempts, _last_failed_time
    _failed_attempts += 1
    _last_failed_time = time.time()
    logger.warning("Vault unlock failed — attempt #%d", _failed_attempts)


def _reset_rate_limit() -> None:
    global _failed_attempts, _last_failed_time
    _failed_attempts = 0
    _last_failed_time = 0


# ── Auto-lock timer ─────────────────────────────────────────────────

def _start_auto_lock_timer() -> None:
    """(Re)start the auto-lock inactivity timer."""
    global _auto_lock_timer

    _cancel_auto_lock_timer()

    if _auto_lock_minutes <= 0:
        return  # Disabled

    def _on_timeout():
        logger.info(
            "Vault auto-lock triggered after %dmin inactivity",
            _auto_lock_minutes,
        )
        try:
            auto_lock()
        except Exception as e:
            logger.error("Auto-lock failed: %s", e)

    _auto_lock_timer = Timer(_auto_lock_minutes * 60, _on_timeout)
    _auto_lock_timer.daemon = True
    _auto_lock_timer.start()
    logger.debug("Auto-lock timer set: %dmin", _auto_lock_minutes)


def _cancel_auto_lock_timer() -> None:
    """Cancel any pending auto-lock timer."""
    global _auto_lock_timer
    if _auto_lock_timer is not None:
        _auto_lock_timer.cancel()
        _auto_lock_timer = None


def touch_activity(request_path: str = "", request_method: str = "GET") -> None:
    """Reset auto-lock timer on user activity.

    Only resets for user-initiated requests, NOT background polling.
    """
    if not _session_passphrases:
        return

    # Ignore background polling endpoints
    _polling_endpoints = {
        "/api/status",
        "/api/health",
        "/api/vault/status",
    }

    if request_path in _polling_endpoints and request_method in ("GET", "POST"):
        return

    if request_path.startswith("/static/"):
        return

    _start_auto_lock_timer()


def _secure_delete(path: Path) -> None:
    """Overwrite file with random data before deleting."""
    try:
        size = path.stat().st_size
        for _ in range(3):
            with open(path, "wb") as f:
                f.write(os.urandom(max(size, 1)))
                f.flush()
                os.fsync(f.fileno())
        path.unlink()
    except Exception:
        with contextlib.suppress(Exception):
            path.unlink()


# ═══════════════════════════════════════════════════════════════════════
#  Core vault operations
# ═══════════════════════════════════════════════════════════════════════

def vault_status(secret_path: Path) -> dict:
    """Check vault status for a given secret file.

    Args:
        secret_path: Path to the secret file (e.g. /project/.env).

    Returns:
        Dict with 'locked' bool and metadata.
    """
    vault_path = _vault_path_for(secret_path)
    env_exists = secret_path.exists()
    vault_exists = vault_path.exists()

    if vault_exists and not env_exists:
        result: dict[str, Any] = {
            "locked": True,
            "vault_file": vault_path.name,
        }
    elif env_exists:
        result = {
            "locked": False,
            "vault_file": vault_path.name if vault_exists else None,
        }
    else:
        result = {"locked": False, "vault_file": None, "empty": True}

    result["auto_lock_minutes"] = _auto_lock_minutes
    result["has_passphrase"] = _pp_key(secret_path) in _session_passphrases

    rate_info = _check_rate_limit()
    if rate_info:
        result["rate_limited"] = True
        result["retry_after"] = rate_info["retry_after"]

    return result


def lock_vault(secret_path: Path, passphrase: str) -> dict:
    """Encrypt a secret file and securely delete the plaintext.

    Args:
        secret_path: Path to the secret file.
        passphrase: User-chosen passphrase (min 4 chars).

    Returns:
        Success dict.

    Raises:
        ValueError: If file not found, passphrase too short.
    """

    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    vault_path = _vault_path_for(secret_path)

    if not secret_path.exists():
        raise ValueError(f"{secret_path.name} not found — nothing to lock")

    if not passphrase or len(passphrase) < 4:
        raise ValueError("Passphrase must be at least 4 characters")

    try:
        plaintext = secret_path.read_bytes()

        salt = os.urandom(SALT_BYTES)
        iv = os.urandom(IV_BYTES)
        key = _derive_key(passphrase, salt)

        aesgcm = AESGCM(key)
        ct_and_tag = aesgcm.encrypt(iv, plaintext, None)
        ciphertext = ct_and_tag[:-TAG_BYTES]
        tag = ct_and_tag[-TAG_BYTES:]

        envelope = {
            "vault": True,
            "version": 1,
            "algorithm": "aes-256-gcm",
            "kdf": "pbkdf2-sha256",
            "kdf_iterations": KDF_ITERATIONS,
            "salt": base64.b64encode(salt).decode("ascii"),
            "iv": base64.b64encode(iv).decode("ascii"),
            "tag": base64.b64encode(tag).decode("ascii"),
            "ciphertext": base64.b64encode(ciphertext).decode("ascii"),
            "original_name": secret_path.name,
        }

        vault_path.write_text(
            json.dumps(envelope, indent=2) + "\n",
            encoding="utf-8",
        )

        _secure_delete(secret_path)

        # Remove passphrase for this file — it's locked now
        _set_passphrase(secret_path, None)

        if not _session_passphrases:
            _cancel_auto_lock_timer()

        logger.info("Vault locked — %s encrypted and deleted", secret_path.name)
        _audit(
            "🔒 Vault Locked",
            f"{secret_path.name} encrypted and plaintext securely deleted",
            action="locked",
            target=secret_path.name,
            detail={"file": secret_path.name},
            before_state={"locked": False},
            after_state={"locked": True},
        )
        return {"success": True, "message": f"Vault locked ({secret_path.name})"}
    except ValueError:
        raise
    except Exception as exc:
        _audit(
            "❌ Vault Lock Failed",
            f"{secret_path.name}: {exc}",
            detail={"file": secret_path.name, "error": str(exc)},
        )
        raise


def unlock_vault(secret_path: Path, passphrase: str) -> dict:
    """Decrypt a vault file back to its plaintext secret file.

    Args:
        secret_path: Path to the original secret file.
        passphrase: The passphrase used during lock.

    Returns:
        Success dict.

    Raises:
        ValueError: If vault not found, wrong passphrase, rate limited.
    """

    rate_info = _check_rate_limit()
    if rate_info:
        raise ValueError(rate_info["error"])

    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    vault_path = _vault_path_for(secret_path)

    if not vault_path.exists():
        raise ValueError("No vault file found — nothing to unlock")

    if secret_path.exists():
        raise ValueError(
            f"{secret_path.name} already exists — vault is already unlocked"
        )

    envelope = json.loads(vault_path.read_text(encoding="utf-8"))

    if not envelope.get("vault"):
        raise ValueError("Invalid vault file format")

    salt = base64.b64decode(envelope["salt"])
    iv = base64.b64decode(envelope["iv"])
    tag = base64.b64decode(envelope["tag"])
    ciphertext = base64.b64decode(envelope["ciphertext"])

    key = _derive_key(passphrase, salt)
    aesgcm = AESGCM(key)

    try:
        plaintext = aesgcm.decrypt(iv, ciphertext + tag, None)
    except Exception as e:
        _record_failed_attempt()
        _audit(
            "❌ Vault Unlock Failed",
            f"{secret_path.name}: Wrong passphrase",
            detail={"file": secret_path.name, "error": "Wrong passphrase — decryption failed"},
        )
        raise ValueError("Wrong passphrase — decryption failed") from e

    _reset_rate_limit()

    ensure_ignored(secret_path)
    secret_path.write_bytes(plaintext)

    with contextlib.suppress(Exception):
        vault_path.unlink()

    _set_passphrase(secret_path, passphrase)

    _start_auto_lock_timer()

    logger.info("Vault unlocked — %s restored", secret_path.name)
    _audit(
        "🔓 Vault Unlocked",
        f"{secret_path.name} decrypted and restored",
        action="unlocked",
        target=secret_path.name,
        detail={"file": secret_path.name},
        before_state={"locked": True},
        after_state={"locked": False},
    )
    return {"success": True, "message": "Vault unlocked"}


def auto_lock() -> dict:
    """Auto-lock ALL unlocked vaults using their stored passphrases.

    Called by the inactivity timer. Iterates every registered
    passphrase and locks the corresponding file. After a switch, that is
    the file where the environment was saved, and not the new ``.env``.
    """
    with _lock:
        snapshot = dict(_session_passphrases)

    if not snapshot:
        logger.warning("Auto-lock skipped — no passphrases in memory")
        return {"success": False, "message": "No passphrases stored"}

    from devops_control_plane.core.context import get_project_root
    project_root = get_project_root()
    if project_root is None:
        logger.warning("Auto-lock skipped — no project root set")
        return {"success": False, "message": "No project root configured"}

    locked = []
    skipped = []

    for key, passphrase in snapshot.items():
        env_path = _file_for_key(key)
        own_key = env_path is not None and _pp_key(env_path)
        if env_path is None or (own_key != key and own_key in snapshot):
            skipped.append(Path(key[0]).name)
            continue
        if not env_path.exists():
            skipped.append(env_path.name)
            continue
        try:
            lock_vault(env_path, passphrase)
            locked.append(env_path.name)
        except Exception as e:
            logger.error("Auto-lock failed for %s: %s", env_path.name, e)
            skipped.append(env_path.name)

    # Clear all stored passphrases
    with _lock:
        _session_passphrases.clear()

    msg = f"Auto-locked: {', '.join(locked)}" if locked else "Nothing to lock"
    if skipped:
        msg += f" (skipped: {', '.join(skipped)})"

    logger.info("Auto-lock complete: %s", msg)
    return {"success": bool(locked), "message": msg}


def register_passphrase(passphrase: str, secret_path: Path) -> dict:
    """Store a vault passphrase in memory without locking.

    Used when the vault is unlocked but the server has no passphrase
    in memory — auto-lock can't fire.

    Args:
        passphrase: The user's existing vault passphrase.
        secret_path: Path to the secret file (for validation).

    Returns:
        Success dict.

    Raises:
        ValueError: If passphrase is empty or wrong.
    """

    if not passphrase or not passphrase.strip():
        raise ValueError("Passphrase cannot be empty")

    rate_info = _check_rate_limit()
    if rate_info:
        raise ValueError(rate_info["error"])

    vault_path = _vault_path_for(secret_path)

    if not secret_path.exists():
        raise ValueError("Vault is locked — use unlock instead")

    # Validate passphrase against vault file if it exists
    if vault_path.exists():
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM

        try:
            envelope = json.loads(vault_path.read_text(encoding="utf-8"))
            if not envelope.get("vault"):
                raise ValueError("Invalid vault file format")

            salt = base64.b64decode(envelope["salt"])
            iv = base64.b64decode(envelope["iv"])
            tag = base64.b64decode(envelope["tag"])
            ciphertext = base64.b64decode(envelope["ciphertext"])

            key = _derive_key(passphrase, salt)
            aesgcm = AESGCM(key)
            aesgcm.decrypt(iv, ciphertext + tag, None)  # Validate only

        except (KeyError, json.JSONDecodeError) as e:
            raise ValueError("Invalid vault file — cannot validate passphrase") from e
        except ValueError:
            raise
        except Exception as e:
            _record_failed_attempt()
            _audit(
                "❌ Passphrase Registration Failed",
                f"{secret_path.name}: Wrong passphrase",
                detail={"file": secret_path.name, "error": "Wrong passphrase"},
            )
            raise ValueError("Wrong passphrase") from e

        _reset_rate_limit()

    _set_passphrase(secret_path, passphrase)

    _start_auto_lock_timer()

    logger.info("Passphrase registered — auto-lock enabled")
    _audit(
        "🔑 Passphrase Registered",
        f"Passphrase stored in memory for {secret_path.name}, auto-lock enabled",
        action="registered",
        target=secret_path.name,
        detail={"file": secret_path.name},
        after_state={"auto_lock": True},
    )
    return {"success": True, "message": "Passphrase registered — auto-lock enabled"}


def set_auto_lock_minutes(minutes: int) -> dict:
    """Configure the auto-lock timeout.

    Args:
        minutes: Minutes of inactivity before auto-lock. 0 to disable.

    Returns:
        Dict with success, auto_lock_minutes, and message.
    """
    global _auto_lock_minutes
    _auto_lock_minutes = max(0, minutes)

    if _session_passphrases:
        _start_auto_lock_timer()

    logger.info(
        "Auto-lock timeout set to %dmin%s",
        _auto_lock_minutes,
        " (disabled)" if _auto_lock_minutes == 0 else "",
    )
    _audit(
        "⏱️ Auto-Lock Config",
        f"Auto-lock {'set to ' + str(minutes) + 'min' if minutes > 0 else 'disabled'}",
        action="configured",
        target="auto-lock",
        detail={"minutes": minutes},
        after_state={"minutes": minutes, "enabled": minutes > 0},
    )
    return {
        "success": True,
        "auto_lock_minutes": minutes,
        "message": f"Auto-lock set to {minutes}min"
                   if minutes > 0 else "Auto-lock disabled",
    }


# ═══════════════════════════════════════════════════════════════════════
#  Project root registration — delegates to devops_control_plane.core.context
# ═══════════════════════════════════════════════════════════════════════

def set_project_root(root: Path) -> None:
    """Register the project root (delegates to core.context)."""
    from devops_control_plane.core.context import set_project_root as _ctx_set
    _ctx_set(root)


def get_project_root() -> Path | None:
    """Return the registered project root (delegates to core.context)."""
    from devops_control_plane.core.context import get_project_root as _ctx_get
    return _ctx_get()
