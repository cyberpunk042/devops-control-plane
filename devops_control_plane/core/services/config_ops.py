"""
Config operations — read/write project.yml, detect content folders.

Channel-independent: no Flask or HTTP dependency.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import yaml

from devops_control_plane.core.services.audit_helpers import make_auditor
from devops_control_plane.core.services.yaml_edit import save_yaml

logger = logging.getLogger(__name__)

# ── Audit helper ────────────────────────────────────────────────


_audit = make_auditor("config")


# ── Skip directories for content folder detection ───────────────

_SKIP_DIRS = frozenset({
    "node_modules", "__pycache__", ".git", "venv", ".venv",
    "env", "dist", "build", "target", "out", ".tox",
    ".mypy_cache", ".pytest_cache", ".ruff_cache",
    "state", "stacks", "automations",
})

_COMMON_CONTENT_NAMES = frozenset({
    "docs", "media", "content", "assets", "images", "files",
    "uploads", "resources", "public", "static", "data",
    "backups", "backup", "archive", "notes", "wiki",
})

# Infrastructure directories — auto-created by the system, not user-managed.
# Always shown in the wizard for awareness; state-aware (exists / not yet).
_INFRA_DIRS: list[dict] = [
    {
        "name": ".ledger",
        "role": "ledger",
        "icon": "📒",
        "description": "Git worktree for chat threads, trace snapshots, and audit records",
        "shared": True,
    },
    {
        "name": ".state",
        "role": "state",
        "icon": "💾",
        "description": "Local cache — preferences, audit scores, pending audits, run history, traces",
        "shared": False,
    },
    {
        "name": ".backup",
        "role": "backup",
        "icon": "🗄️",
        "description": "Backup archives created from the Content tab's Archive view",
        "shared": False,
    },
    {
        "name": ".large",
        "role": "large",
        "icon": "📦",
        "description": "Optimised large files (gitignored, virtual in parent). Can appear at any folder level",
        "shared": False,
    },
    {
        "name": ".pages",
        "role": "pages",
        "icon": "🌐",
        "description": "Generated site output from the Pages pipeline",
        "shared": False,
    },
]


# ── Read Config ─────────────────────────────────────────────────


def read_config(project_root: Path, config_path: Path | None = None) -> dict:
    """Read the current project.yml as structured JSON.

    Args:
        project_root: Project root directory.
        config_path: Optional explicit path to project.yml.

    Returns:
        {"exists": bool, "config": {...}, "path": str | None}
        or {"error": "..."} on failure.
    """
    if config_path is None:
        from devops_control_plane.core.config.loader import find_project_file
        config_path = find_project_file(project_root)

    if config_path is None or not config_path.is_file():
        return {
            "exists": False,
            "config": {
                "version": 1,
                "name": "",
                "description": "",
                "repository": "",
                "domains": [],
                "environments": [],
                "modules": [],
                "external": {},
            },
        }

    try:
        raw = config_path.read_text(encoding="utf-8")
        data = yaml.safe_load(raw)
        if not isinstance(data, dict):
            data = {}
    except Exception as e:
        return {"error": f"Failed to read config: {e}"}

    # Normalize — handle both flat and nested "project" key formats
    conf = data.get("project", data) if "project" in data else data

    return {
        "exists": True,
        "path": str(config_path),
        "config": {
            "version": conf.get("version", 1),
            "name": conf.get("name", ""),
            "description": conf.get("description", ""),
            "repository": conf.get("repository", ""),
            "domains": conf.get("domains", []),
            "environments": conf.get("environments", []),
            "modules": conf.get("modules", []),
            "content_folders": conf.get("content_folders", []),
            "smart_folders": conf.get("smart_folders", []),
            "external": conf.get("external", {}),
        },
    }


# ── Save Config ─────────────────────────────────────────────────


def save_config(
    project_root: Path,
    config: dict,
    config_path: Path | None = None,
) -> dict:
    """Save updated project.yml config from wizard data.

    Args:
        project_root: Project root directory.
        config: Config dict with name, description, modules, etc.
        config_path: Optional explicit path to write to.

    Returns:
        {"ok": True, "path": "..."} or {"error": "..."}.
    """
    if not config.get("name"):
        return {"error": "Project name is required"}

    # Build YAML structure
    yml: dict[str, Any] = {
        "version": config.get("version", 1),
        "name": config["name"],
    }

    if config.get("description"):
        yml["description"] = config["description"]
    if config.get("repository"):
        yml["repository"] = config["repository"]
    if config.get("domains"):
        yml["domains"] = config["domains"]

    # Environments
    envs = config.get("environments", [])
    if envs:
        yml["environments"] = envs

    # Modules
    modules = config.get("modules", [])
    if modules:
        yml["modules"] = modules

    # Content folders (from wizard's _contentFolders internal key)
    content_folders = config.get("_contentFolders") or config.get("content_folders")
    if content_folders:
        yml["content_folders"] = content_folders

    # Smart folders
    smart_folders = config.get("smart_folders")
    if smart_folders:
        yml["smart_folders"] = smart_folders

    # External
    ext = config.get("external", {})
    if ext:
        yml["external"] = ext

    # Resolve target path
    if config_path is None:
        from devops_control_plane.core.config.loader import find_project_file
        config_path = find_project_file(project_root)
    if config_path is None:
        config_path = project_root / "project.yml"

    # ── Preserve keys that save_config doesn't manage ───────────
    # Other subsystems (e.g. Pages) store their config under their
    # own top-level key in project.yml.  We must not silently drop
    # those sections when the wizard saves.
    _wizard_keys = {
        "version", "name", "description", "repository",
        "domains", "environments", "modules",
        "content_folders", "smart_folders", "external",
    }
    if config_path.is_file():
        try:
            existing = yaml.safe_load(config_path.read_text(encoding="utf-8")) or {}
        except Exception:
            existing = {}
        # Everything can also be under a "project" key: it stays there
        nested = existing.get("project")
        before = nested if isinstance(nested, dict) else existing
        for k, v in before.items():
            if k not in _wizard_keys and k not in yml:
                yml[k] = v
        if "version" not in before and yml["version"] == 1:
            del yml["version"]  # the default: not worth a line
        if isinstance(nested, dict):
            yml = {**{k: v for k, v in existing.items() if k not in yml}, "project": yml}

    header = (
        "# project.yml — Control Plane Configuration\n"
        "#\n"
        "# Generated/updated by DevOps Control Plane.\n"
        "# Manual edits are welcome.\n\n"
    )

    try:
        save_yaml(config_path, yml, header=header)
    except Exception as e:
        return {"error": f"Failed to save: {e}"}

    _audit(
        "⚙️ Config Saved",
        f"project.yml saved ({config.get('name', '?')})",
        action="saved",
        target="project.yml",
        detail={"project": config.get("name", "?"), "path": str(config_path)},
    )

    return {"ok": True, "path": str(config_path)}


# ── Detect Content Folders ──────────────────────────────────────


def detect_content_folders(
    project_root: Path,
    *,
    include_hidden: bool = False,
) -> list[dict]:
    """List detected content folders and suggest common ones.

    Args:
        project_root: Project root directory.
        include_hidden: If True, also return known infrastructure directories
            (``.ledger``, ``.state``, ``.backup``, ``.large``, ``.pages``)
            tagged with ``type: "infrastructure"``.  These are always listed
            regardless of whether they exist — the system creates them
            automatically when needed.

    Returns:
        List of {"name", "path", "file_count", "suggested", ...} dicts.
        Infrastructure entries additionally carry ``type``, ``role``,
        ``icon``, ``description``, ``shared``, and ``exists`` keys.
    """
    detected: list[dict] = []

    for entry in sorted(project_root.iterdir()):
        if not entry.is_dir():
            continue
        name = entry.name
        if name.startswith(".") or name.startswith("_"):
            continue
        if name in _SKIP_DIRS:
            continue

        # Count files recursively (limit scan depth)
        file_count = _count_files(entry)

        is_suggested = name.lower() in _COMMON_CONTENT_NAMES
        detected.append({
            "name": name,
            "path": name,
            "file_count": file_count,
            "suggested": is_suggested,
        })

    if include_hidden:
        for infra in _INFRA_DIRS:
            d = project_root / infra["name"]
            exists = d.is_dir()
            file_count = _count_files(d) if exists else 0
            detected.append({
                "name": infra["name"],
                "path": infra["name"],
                "file_count": file_count,
                "exists": exists,
                "type": "infrastructure",
                "role": infra["role"],
                "icon": infra["icon"],
                "description": infra["description"],
                "shared": infra["shared"],
                "suggested": False,
            })

    return detected


def _count_files(folder: Path, limit: int = 999) -> int:
    """Count files recursively with a cap to avoid slow scans."""
    count = 0
    try:
        for f in folder.rglob("*"):
            if f.is_file():
                count += 1
            if count > limit:
                break
    except PermissionError:
        pass
    return count
