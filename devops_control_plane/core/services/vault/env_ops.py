"""
Vault .env file operations — channel-independent service.

Manages .env file CRUD: key listing with classification, template-based
creation, section management, key add/update/delete/move, metadata tags,
local-only markers, and environment activation (file swapping).

Extracted from ``devops_control_plane/ui/web/routes_vault.py``.
No Flask dependency — every function takes explicit ``env_path``
or ``project_root`` parameters.
"""

from __future__ import annotations

import base64
import logging
import os
import re
import shutil
from pathlib import Path

from devops_control_plane.core.data import (
    classify_key,
    get_registry as _registry,
)
from devops_control_plane.core.services.audit_helpers import make_auditor

logger = logging.getLogger(__name__)


_audit = make_auditor("vault")


# ═══════════════════════════════════════════════════════════════════
#  Constants
# ═══════════════════════════════════════════════════════════════════

_ACTIVE_MARKER = ".env.active"


# Module-level alias so existing ``ENV_TEMPLATE_SECTIONS`` references
# keep working.  It's now a thin wrapper around the registry.
ENV_TEMPLATE_SECTIONS: list[dict] = []  # populated on first use


def _ensure_templates() -> list[dict]:
    """Return env template sections, loading from registry on first call."""
    global ENV_TEMPLATE_SECTIONS
    if not ENV_TEMPLATE_SECTIONS:
        ENV_TEMPLATE_SECTIONS = _registry().env_templates
    return ENV_TEMPLATE_SECTIONS


def read_env_values(env_path: Path) -> dict[str, str]:
    """Read raw key=value pairs from .env file."""
    if not env_path.exists():
        return {}
    values: dict[str, str] = {}
    for line in env_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        if "# local-only" in line:
            line = line[: line.index("# local-only")].rstrip()
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip()
        if (
            len(value) >= 2
            and value[0] == value[-1]
            and value[0] in ('"', "'")
        ):
            value = value[1:-1]
        values[key] = value
    return values


def _find_section_end(lines: list[str], section: str) -> int:
    """Find the line index where new keys should be inserted for a section.

    If the section exists, returns the index after its last key.
    If not, appends a new section header and returns the index after it.
    """
    if not section:
        return len(lines)

    section_re = re.compile(
        r"^#\s*(?:[─━═\-=]{2,}\s*)?([A-Za-z][\w\s/()]+?)\s*(?:[─━═\-=]{2,})?\s*$"
    )

    current_section = "General"
    last_key_idx: dict[str, int] = {}

    for i, line in enumerate(lines):
        stripped = line.strip()
        if stripped.startswith("#"):
            comment_body = stripped.lstrip("#").strip()
            m = section_re.match(stripped)
            if m:
                current_section = m.group(1).strip()
                last_key_idx.setdefault(current_section, i)
                continue
            if (
                comment_body
                and comment_body == comment_body.upper()
                and len(comment_body) > 3
                and not comment_body.startswith("!")
                and "=" not in comment_body
            ):
                current_section = comment_body.title()
                last_key_idx.setdefault(current_section, i)
                continue
            continue

        if stripped and "=" in stripped:
            last_key_idx[current_section] = i

    for name, idx in last_key_idx.items():
        if name.lower() == section.lower():
            return idx + 1

    lines.append("")
    lines.append(f"# ── {section} ──")
    return len(lines)


def _write_env(env_path: Path, lines: list[str]) -> None:
    """Write lines back to .env with trailing newline."""
    final = "\n".join(lines)
    if not final.endswith("\n"):
        final += "\n"
    env_path.write_text(final, encoding="utf-8")


# ═══════════════════════════════════════════════════════════════════
#  Environment activation (file swapping)
# ═══════════════════════════════════════════════════════════════════


def read_active_env(project_root: Path) -> str:
    """Read which environment is currently active (empty = single-env mode)."""
    marker = project_root / _ACTIVE_MARKER
    if marker.exists():
        return marker.read_text(encoding="utf-8").strip()
    return ""


def _env_pair(project_root: Path, name: str = "") -> list[Path]:
    """The readable and locked files of an environment (of the active one if no name)."""
    base = f".env.{name}" if name else ".env"
    return [project_root / base, project_root / f"{base}.vault"]


def _existing(paths: list[Path]) -> list[Path]:
    return [p for p in paths if p.exists()]


def _modified(paths: list[Path]) -> int:
    """When the newest of these files changed (0 if there are none)."""
    return max((p.stat().st_mtime_ns for p in paths), default=0)


def _copy_as(files: list[Path], project_root: Path, name: str) -> str:
    """Copy files to the environment ``name``. Returns the name of the first copy."""
    copies = []
    for path in files:
        dest = _env_pair(project_root, name)[path.name.endswith(".vault")]
        shutil.copy2(str(path), str(dest))
        copies.append(dest.name)
    return copies[0]


def _back_up(files: list[Path], project_root: Path, label: str = "") -> str:
    """Copy files to ``.env[.<label>].backup``, never over an earlier backup."""
    base = f"{label}.backup" if label else "backup"
    name, n = base, 1
    while _existing(_env_pair(project_root, name)):
        n += 1
        name = f"{base}-{n}"
    saved = _copy_as(files, project_root, name)
    logger.info("Backed up %s → %s", files[0].name, saved)
    return saved


def _remove(path: Path) -> None:
    """Remove a superseded copy. Readable ones are overwritten first."""
    from devops_control_plane.core.services.vault.core import _secure_delete

    if path.name.endswith(".vault"):
        path.unlink()
    else:
        _secure_delete(path)


def _default_env(project_root: Path) -> str:
    """The default environment in project.yml (empty if there is none)."""
    from devops_control_plane.core.config.loader import ConfigError, load_project

    try:
        project = load_project(project_root / "project.yml")
    except ConfigError:
        return ""
    return next((e.name.strip().lower() for e in project.environments if e.default), "")


def _save_unnamed(project_root: Path, new_name: str) -> str:
    """Save .env before the first switch, when its environment isn't known.

    Returns the name of the copy, or empty when there was nothing to save.
    """
    live = _existing(_env_pair(project_root))
    others = [p for p in project_root.glob(".env.*") if p.is_file() and p not in live]
    saved_contents = {p.read_bytes() for p in others}
    if all(p.read_bytes() in saved_contents for p in live):
        return ""

    default = _default_env(project_root)
    if default and default != new_name and not _existing(_env_pair(project_root, default)):
        return _copy_as(live, project_root, default)
    return _back_up(live, project_root)


def _save_active(project_root: Path, current: str) -> str:
    """Save .env under the name of the active environment.

    ``.env`` and ``.env.<current>`` start as copies, but both can be edited: the
    dashboard edits the second one. The newest wins. If both changed since the
    last switch, the other is backed up.

    Returns the name of the backup, or empty when none was needed.
    """
    live = _existing(_env_pair(project_root))
    named = _existing(_env_pair(project_root, current))
    if not live:
        return ""

    last_switch = (project_root / _ACTIVE_MARKER).stat().st_mtime_ns
    keep_named = _modified(named) > _modified(live)
    kept, dropped = (named, live) if keep_named else (live, named)

    backup = ""
    if _modified(dropped) > last_switch:
        contents = {p.read_bytes() for p in kept}
        if any(p.read_bytes() not in contents for p in dropped):
            backup = _back_up(dropped, project_root, current)

    if not keep_named:
        _copy_as(live, project_root, current)
        # A readable copy must not outlive the lock, nor the reverse.
        for path, live_path in zip(
            _env_pair(project_root, current), _env_pair(project_root), strict=True,
        ):
            if path.exists() and not live_path.exists():
                _remove(path)
    return backup


def activate_env(
    project_root: Path,
    new_name: str,
    *,
    vault_module: object | None = None,
) -> dict:
    """Swap .env files to make a different environment active.

    No change is ever discarded: what can't be saved under the name of an
    environment is kept in a ``.backup`` file.

    Flow:
        1. Save current .env → .env.<old_active>
        2. Copy .env.<new_active> → .env
        3. Write marker file .env.active
        4. Handles .env.vault files too

    Args:
        vault_module: The vault module providing _vault_path_for.
                      Passed in to avoid circular imports.

    Returns:
        Dict with ``success``, ``previous``, ``active`` and ``state``, plus
        ``saved_as`` (name given to .env on the first switch) and ``backup``
        when they apply. Dict with ``error`` when nothing was changed.
    """
    if not new_name:
        return {"error": "Missing environment name"}

    new_name = new_name.strip().lower()
    current = read_active_env(project_root)

    if current == new_name:
        return {"error": f"Already active: {new_name}"}

    env_path, env_vault = _env_pair(project_root)
    target = _existing(_env_pair(project_root, new_name))

    # Target environment must exist (as .env.<name> or .env.<name>.vault)
    if not target:
        return {"error": f"No .env.{new_name} or .env.{new_name}.vault found"}

    # Step 1: Save current .env → .env.<current>
    from devops_control_plane.core.services.vault.core import name_passphrase

    saved_as, backups = "", []
    if current:
        backups.append(_save_active(project_root, current))
    else:
        saved_as = _save_unnamed(project_root, new_name)
        same = env_path.exists() and any(p.read_bytes() == env_path.read_bytes() for p in target)
        if saved_as or same:
            name_passphrase(env_path, saved_as.removeprefix(".env.") or new_name)

    # Both versions of the target can't be active: keep the newest, back up the other
    if len(target) == 2:
        target.sort(key=lambda p: p.stat().st_mtime_ns)
        older = target.pop(0)
        backups.append(_back_up([older], project_root, new_name))
        _remove(older)

    # Step 2: Copy .env.<new> → .env
    source = target[0]
    active_path, other_path = (
        (env_vault, env_path) if source.name.endswith(".vault") else (env_path, env_vault)
    )
    shutil.copy2(str(source), str(active_path))
    logger.info("Activated %s → %s", source.name, active_path.name)
    if other_path.exists():
        _remove(other_path)

    # Step 3: Update marker
    marker = project_root / _ACTIVE_MARKER
    marker.write_text(new_name, encoding="utf-8")

    result = {
        "success": True,
        "previous": current or "(none)",
        "active": new_name,
        "state": "unlocked" if env_path.exists() else "locked",
    }
    if saved_as:
        result["saved_as"] = saved_as
    if any(backups):
        result["backup"] = ", ".join(filter(None, backups))
    _audit(
        "🔄 Env Activated",
        f"Active environment switched to '{new_name}'",
        action="switched",
        target=".env",
        detail={"environment": new_name},
        after_state={"active_env": new_name},
    )
    return result


# ═══════════════════════════════════════════════════════════════════
#  Key listing with classification
# ═══════════════════════════════════════════════════════════════════


def list_keys_enriched(
    env_path: Path,
    vault_path: Path | None = None,
) -> dict:
    """List .env keys with masked values and classification.

    Returns:
        - keys: flat list enriched with ``kind`` and raw value for config keys
        - sections: grouped by .env comment sections
        - state: 'unlocked', 'locked', or 'empty'
    """
    from devops_control_plane.core.services.vault.core import _vault_path_for
    from devops_control_plane.core.services.vault.io import list_env_keys, list_env_sections

    if vault_path is None:
        vault_path = _vault_path_for(env_path)

    keys = list_env_keys(env_path)
    raw_values = read_env_values(env_path)

    for k in keys:
        kind = classify_key(k["key"])
        k["kind"] = kind
        if kind == "config":
            k["value"] = raw_values.get(k["key"], "")

    sections = list_env_sections(env_path)
    sections.sort(key=lambda s: 0 if "content vault" in s.get("name", "").lower() else 1)

    for section in sections:
        for k in section["keys"]:
            kind = classify_key(k["key"])
            k["kind"] = kind
            if kind == "config":
                k["value"] = raw_values.get(k["key"], "")

    if env_path.exists():
        state = "unlocked"
    elif vault_path.exists():
        state = "locked"
    else:
        state = "empty"

    return {"keys": keys, "sections": sections, "state": state}


# ═══════════════════════════════════════════════════════════════════
#  Template operations
# ═══════════════════════════════════════════════════════════════════


def get_templates() -> list[dict]:
    """Return available .env template sections for UI display."""
    sections = []
    for s in _ensure_templates():
        sections.append({
            "id": s["id"],
            "name": s["name"],
            "description": s["description"],
            "special": s.get("special", False),
            "keys": [
                {
                    "key": k["key"],
                    "has_default": bool(k["default"] and k["default"] != "__auto_generate__"),
                    "comment": k.get("comment", ""),
                }
                for k in s["keys"]
            ],
        })
    return sections


# ═══════════════════════════════════════════════════════════════════
#  Create .env
# ═══════════════════════════════════════════════════════════════════


def create_env(
    env_path: Path,
    *,
    entries: list[dict] | None = None,
    template_sections: list[str] | None = None,
) -> dict:
    """Create a new .env file from template sections and/or key-value pairs."""
    from datetime import datetime

    entries = entries or []
    template_sections = template_sections or []

    if env_path.exists():
        return {"error": f"{env_path.name} already exists"}

    lines = [
        "# Auto-generated by DevOps Control Plane",
        f"# Created at: {datetime.now().isoformat()}",
        "",
    ]

    key_count = 0

    if template_sections:
        section_map = {s["id"]: s for s in _ensure_templates()}

        ordered = []
        if "content_vault" in template_sections:
            ordered.append("content_vault")
        for sid in template_sections:
            if sid != "content_vault" and sid in section_map:
                ordered.append(sid)

        for sid in ordered:
            section = section_map[sid]
            dash_len = max(0, 48 - len(section["name"]))
            lines.append(f"# ── {section['name']} {'─' * dash_len}")

            for k in section["keys"]:
                value = k["default"]

                if value == "__auto_generate__":
                    raw = os.urandom(32)
                    value = base64.urlsafe_b64encode(raw).decode()

                comment = f"  # {k['comment']}" if k.get("comment") else ""

                if value:
                    lines.append(f"{k['key']}={value}{comment}")
                else:
                    lines.append(f"# {k['key']}={comment.strip()}")

                key_count += 1

            lines.append("")

    if entries:
        if template_sections:
            lines.append("# ── Custom ─────────────────────────────────────────")

        for entry in entries:
            key = entry.get("key", "").strip()
            value = entry.get("value", "").strip()
            if not key:
                continue
            if " " in value or "#" in value or "=" in value or not value:
                value = f'"{value}"'
            lines.append(f"{key}={value}")
            key_count += 1

        lines.append("")

    if not template_sections and not entries:
        raw = os.urandom(32)
        enc_key = base64.urlsafe_b64encode(raw).decode()
        lines.extend([
            "# ── Content Vault ──────────────────────────────────",
            f"CONTENT_VAULT_ENC_KEY={enc_key}  # Auto-generated AES-256 key",
            "",
        ])
        key_count = 1

    lines.append("")
    env_path.write_text("\n".join(lines), encoding="utf-8")

    logger.info("Created %s with %d entries", env_path.name, key_count)
    _audit(
        "📄 Env Created",
        f"{env_path.name} created with {key_count} entries",
        action="created",
        target=env_path.name,
        detail={
            "file": env_path.name,
            "template_sections": template_sections,
            "custom_entries": len(entries),
        },
        after_state={"sections": len(template_sections), "custom_keys": len(entries)},
    )
    return {
        "success": True,
        "message": f"{env_path.name} created with {key_count} entries",
        "path": str(env_path),
    }


# ═══════════════════════════════════════════════════════════════════
# Re-exports — backward compatibility
# ═══════════════════════════════════════════════════════════════════

from devops_control_plane.core.services.vault.env_crud import (  # noqa: F401, E402
    add_keys,
    delete_key,
    get_raw_value,
    move_key,
    rename_section,
    set_meta,
    toggle_local_only,
    update_key,
)
