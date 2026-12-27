"""
Package management — observe & act operations.

Extracted from package_ops.py. Handles:
- Outdated package checking (pip, npm, go, cargo)
- Security auditing (pip-audit, npm audit, cargo audit)
- Package listing (pip, npm)
- Install & update operations

Channel-independent.
"""

from __future__ import annotations

import json
import logging
import os
import re
import shutil
import subprocess
from pathlib import Path

from devops_control_plane.core.services.dependency_mgr.venv_info import (
    NO_ENVIRONMENT,
    pip_command,
    project_python,
)

from .ops import (
    _PACKAGE_MANAGERS,
    _detect_pm_for_dir,
    _run,
)

logger = logging.getLogger(__name__)


def _pip_cmd(project_root: Path, *args: str) -> list[str]:
    """Build a pip command that works on the project's environment.

    Raises:
        ValueError: If the project has no environment, or there is no pip.
    """
    python = project_python(project_root)
    if python is None:
        raise ValueError(NO_ENVIRONMENT)
    return pip_command(python, *args)


def _unavailable(manager: str, project_root: Path) -> str | None:
    """Why a package manager can't run, or None when it can."""
    spec = _PACKAGE_MANAGERS.get(manager)
    if not spec:
        return f"Unknown package manager: {manager}"
    if manager == "pip":  # may be missing from PATH: see _pip_cmd
        return None
    if manager == "gradle" and (project_root / "gradlew").is_file():
        return None
    return None if shutil.which(spec["cli"]) else f"{spec['cli']} not installed"


# ═══════════════════════════════════════════════════════════════════
#  Internal helpers
# ═══════════════════════════════════════════════════════════════════


def _resolve_manager(project_root: Path) -> str | None:
    """Auto-detect the primary package manager for the project root."""
    managers = _detect_pm_for_dir(project_root)
    return managers[0]["id"] if managers else None


# ═══════════════════════════════════════════════════════════════════
#  Observe — outdated
# ═══════════════════════════════════════════════════════════════════


def package_outdated(project_root: Path, *, manager: str | None = None) -> dict:
    """Check for outdated packages.

    Returns:
        {"ok": True, "manager": str, "outdated": [...]} or {"error": "..."}
    """
    if not manager:
        manager = _resolve_manager(project_root)
    if not manager:
        return {"error": "No package manager detected"}

    if problem := _unavailable(manager, project_root):
        return {"error": problem}
    spec = _PACKAGE_MANAGERS[manager]

    if manager == "pip":
        return _pip_outdated(project_root)
    elif manager == "npm":
        return _npm_outdated(project_root)
    elif manager == "go":
        return _go_outdated(project_root)
    elif manager == "cargo":
        return _cargo_outdated(project_root)
    else:
        return {"error": f"Outdated check not implemented for {spec['name']}"}


def _pip_outdated(project_root: Path) -> dict:
    """Check outdated pip packages."""
    try:
        # The project itself isn't on PyPI: a package there with its name is another one
        cmd = _pip_cmd(
            project_root, "list", "--outdated", "--exclude-editable", "--format", "json",
        )
    except ValueError as e:
        return {"error": str(e)}
    r = _run(cmd, cwd=project_root, timeout=60)
    if r.returncode != 0:
        return {"error": r.stderr.strip() or "pip list --outdated failed"}

    try:
        packages = json.loads(r.stdout)
    except json.JSONDecodeError:
        packages = []

    outdated = [
        {
            "name": p.get("name", ""),
            "current": p.get("version", ""),
            "latest": p.get("latest_version", ""),
            "type": p.get("latest_filetype", ""),
        }
        for p in packages
    ]

    return {"ok": True, "manager": "pip", "outdated": outdated, "count": len(outdated)}


def _npm_json(r: subprocess.CompletedProcess[str]) -> tuple[dict, str | None]:
    """What an npm command answered, and what went wrong if it failed.

    npm also exits with an error when it finds something to report.
    """
    try:
        data = json.loads(r.stdout) if r.stdout.strip() else {}
    except json.JSONDecodeError:
        data = None
    if data is None or (not data and r.returncode != 0):
        return {}, r.stderr.strip() or "npm gave an answer that can't be read"
    error = data.get("error")
    if isinstance(error, dict) and ("code" in error or "summary" in error):
        return {}, error.get("summary") or error["code"]
    return data, None


def _npm_outdated(project_root: Path) -> dict:
    """Check outdated npm packages."""
    r = _run(
        ["npm", "outdated", "--json"],
        cwd=project_root,
        timeout=30,
    )
    # npm outdated returns exit code 1 when outdated packages exist
    data, problem = _npm_json(r)
    if problem:
        return {"error": problem}

    outdated = [
        {
            "name": name,
            "current": info.get("current", ""),
            "wanted": info.get("wanted", ""),
            "latest": info.get("latest", ""),
            "type": info.get("type", ""),
        }
        for name, info in data.items()
    ]

    return {"ok": True, "manager": "npm", "outdated": outdated, "count": len(outdated)}


def _go_outdated(project_root: Path) -> dict:
    """Check outdated Go modules."""
    r = _run(
        ["go", "list", "-u", "-m", "-json", "all"],
        cwd=project_root,
        timeout=30,
    )
    if r.returncode != 0:
        return {"error": r.stderr.strip() or "go list failed"}

    outdated = []
    # go list -json outputs one JSON object per line (not an array)
    for line in r.stdout.strip().split("}\n{"):
        line = line.strip()
        if not line.startswith("{"):
            line = "{" + line
        if not line.endswith("}"):
            line = line + "}"
        try:
            mod = json.loads(line)
            update = mod.get("Update")
            if update:
                outdated.append({
                    "name": mod.get("Path", ""),
                    "current": mod.get("Version", ""),
                    "latest": update.get("Version", ""),
                })
        except json.JSONDecodeError:
            continue

    return {"ok": True, "manager": "go", "outdated": outdated, "count": len(outdated)}


def _cargo_outdated(project_root: Path) -> dict:
    """Check outdated Cargo dependencies (requires cargo-outdated)."""
    if not shutil.which("cargo-outdated"):
        return {"error": "This needs cargo-outdated. Install it with: cargo install cargo-outdated"}

    r = _run(
        ["cargo", "outdated", "--workspace", "--format", "json"],
        cwd=project_root,
        timeout=300,
    )
    if r.returncode != 0:
        return {"error": r.stderr.strip() or "cargo outdated failed"}

    # A workspace gives one JSON object per crate, one per line
    try:
        crates = [json.loads(line) for line in r.stdout.splitlines() if line.strip()]
    except json.JSONDecodeError:
        return {"error": "cargo outdated gave an answer that can't be read"}

    found = {
        (d.get("name", ""), d.get("project", ""), d.get("latest", ""))
        for crate in crates for d in crate.get("dependencies", [])
    }
    outdated = [
        {"name": name, "current": current, "latest": latest}
        for name, current, latest in sorted(found)
    ]

    return {"ok": True, "manager": "cargo", "outdated": outdated, "count": len(outdated)}


# ═══════════════════════════════════════════════════════════════════
#  Observe — security audit
# ═══════════════════════════════════════════════════════════════════


def package_audit(project_root: Path, *, manager: str | None = None) -> dict:
    """Run a security audit on dependencies.

    Returns:
        {"ok": True, "manager": str, "vulnerabilities": int, "output": str}
        or {"error": "..."}
    """
    if not manager:
        manager = _resolve_manager(project_root)
    if not manager:
        return {"error": "No package manager detected"}

    if problem := _unavailable(manager, project_root):
        return {"error": problem}
    spec = _PACKAGE_MANAGERS[manager]

    if manager == "pip":
        return _pip_audit(project_root)
    elif manager == "npm":
        return _npm_audit(project_root)
    elif manager == "cargo":
        return _cargo_audit(project_root)
    else:
        return {"error": f"Audit not implemented for {spec['name']}"}


def _pip_audit(project_root: Path) -> dict:
    """Run pip-audit (if installed) on the project's environment."""
    python = project_python(project_root)
    if python is None:
        return {"error": NO_ENVIRONMENT}

    # The project may have its own copy
    path = os.pathsep.join([str(Path(python).parent), os.environ.get("PATH", "")])
    pip_audit = shutil.which("pip-audit", path=path)
    if not pip_audit:
        return {
            "ok": True,
            "manager": "pip",
            "vulnerabilities": 0,
            "details": [],
            "output": "pip-audit not installed. Install with: pip install pip-audit",
            "available": False,
        }

    packages = subprocess.run(
        [python, "-c", "import sysconfig; print(sysconfig.get_path('purelib'))"],
        capture_output=True, text=True, timeout=10,
    ).stdout.strip()
    r = _run(
        [pip_audit, "--format", "json", "--path", packages],
        cwd=project_root,
        timeout=120,
    )

    details: list[dict] = []
    vuln_count = 0
    try:
        data = json.loads(r.stdout)
        for dep in data.get("dependencies", []):
            dep_vulns = dep.get("vulns", [])
            if not dep_vulns:
                continue
            for v in dep_vulns:
                details.append({
                    "package": dep.get("name", "?"),
                    "installed": dep.get("version", "?"),
                    "id": v.get("id", ""),
                    "aliases": v.get("aliases", []),
                    "fix_versions": v.get("fix_versions", []),
                    "description": (v.get("description", "") or "")[:200],
                })
                vuln_count += 1
    except json.JSONDecodeError:
        return {"error": r.stderr.strip()[-500:] or "pip-audit failed"}

    return {
        "ok": True,
        "manager": "pip",
        "vulnerabilities": vuln_count,
        "details": details,
        "available": True,
    }


def _npm_audit(project_root: Path) -> dict:
    """Run npm audit."""
    r = _run(
        ["npm", "audit", "--json"],
        cwd=project_root,
        timeout=60,
    )

    data, problem = _npm_json(r)
    if problem:
        return {"error": problem}
    # One count per severity, and their total
    counts = data.get("metadata", {}).get("vulnerabilities", {})
    total = counts.get("total", sum(counts.values()))

    return {
        "ok": True,
        "manager": "npm",
        "vulnerabilities": total,
        "output": r.stdout.strip()[:2000],
        "available": True,
    }


def _cargo_audit(project_root: Path) -> dict:
    """Run cargo audit (if installed)."""
    if not shutil.which("cargo-audit"):
        return {
            "ok": True,
            "manager": "cargo",
            "vulnerabilities": 0,
            "output": "cargo-audit not installed. Install with: cargo install cargo-audit",
            "available": False,
        }

    r = _run(
        ["cargo", "audit", "--json"],
        cwd=project_root,
        timeout=60,
    )

    try:
        data = json.loads(r.stdout)
        vuln_count = len(data.get("vulnerabilities", {}).get("list", []))
    except json.JSONDecodeError:
        return {"error": r.stderr.strip()[-500:] or "cargo audit failed"}

    return {
        "ok": True,
        "manager": "cargo",
        "vulnerabilities": vuln_count,
        "output": r.stdout.strip()[:2000],
        "available": True,
    }


# ═══════════════════════════════════════════════════════════════════
#  Observe — package listing
# ═══════════════════════════════════════════════════════════════════


def package_list(project_root: Path, *, manager: str | None = None) -> dict:
    """List installed/declared packages.

    Returns:
        {"ok": True, "manager": str, "packages": [...]}
    """
    if not manager:
        manager = _resolve_manager(project_root)
    if not manager:
        return {"error": "No package manager detected"}

    if problem := _unavailable(manager, project_root):
        return {"error": problem}
    spec = _PACKAGE_MANAGERS[manager]

    if manager == "pip":
        return _pip_list(project_root)
    elif manager == "npm":
        return _npm_list(project_root)
    else:
        return {"error": f"List not implemented for {spec['name']}"}


def _pip_list(project_root: Path) -> dict:
    """List installed pip packages."""
    try:
        cmd = _pip_cmd(project_root, "list", "--format", "json")
    except ValueError as e:
        return {"error": str(e)}
    r = _run(cmd, cwd=project_root, timeout=15)
    if r.returncode != 0:
        return {"error": r.stderr.strip() or "pip list failed"}

    try:
        packages = json.loads(r.stdout)
    except json.JSONDecodeError:
        packages = []

    return {
        "ok": True,
        "manager": "pip",
        "packages": [
            {"name": p.get("name", ""), "version": p.get("version", "")}
            for p in packages
        ],
        "count": len(packages),
    }


def _npm_list(project_root: Path) -> dict:
    """List installed npm packages."""
    r = _run(
        ["npm", "list", "--json", "--depth=0"],
        cwd=project_root,
        timeout=15,
    )

    try:
        data = json.loads(r.stdout) if r.stdout.strip() else {}
        deps = data.get("dependencies", {})
    except json.JSONDecodeError:
        deps = {}

    packages = [
        {"name": name, "version": info.get("version", "")}
        for name, info in deps.items()
    ]

    return {
        "ok": True,
        "manager": "npm",
        "packages": packages,
        "count": len(packages),
    }


# ═══════════════════════════════════════════════════════════════════
#  Act — install & update
# ═══════════════════════════════════════════════════════════════════


def _python_install_cmd(project_root: Path, *, upgrade: bool = False) -> list[str]:
    """Command that installs a Python project: itself, or the dependencies it lists.

    A pyproject.toml that only holds tool settings doesn't make a package: pip
    would install an empty "UNKNOWN" one, skip the requirements and succeed.

    Raises:
        ValueError: If the project can't be installed as it is.
    """
    def has(name: str) -> bool:
        return (project_root / name).is_file()

    try:
        pyproject = (project_root / "pyproject.toml").read_text(
            encoding="utf-8", errors="ignore",
        )
    except OSError:
        pyproject = ""
    is_package = has("setup.py") or re.search(
        r"^\[(project|build-system|tool\.poetry)", pyproject, re.MULTILINE,
    )

    target = ["-e", "."]
    if not is_package:
        if has("requirements.txt"):
            target = ["-r", "requirements.txt"]
        elif has("Pipfile"):
            if not shutil.which("pipenv"):
                raise ValueError("This project has a Pipfile: install pipenv first")
            return ["pipenv", "update" if upgrade else "install"]
        elif has("setup.cfg") and not has("pyproject.toml"):
            raise ValueError(
                "setup.cfg alone can't be installed. "
                "Add a pyproject.toml with a [build-system] section."
            )
    return _pip_cmd(project_root, "install", *(["--upgrade"] if upgrade else []), *target)


def package_install(project_root: Path, *, manager: str | None = None) -> dict:
    """Install dependencies.

    Returns:
        {"ok": True, "output": "..."} or {"error": "..."}
    """
    if not manager:
        manager = _resolve_manager(project_root)
    if not manager:
        return {"error": "No package manager detected"}

    if problem := _unavailable(manager, project_root):
        return {"error": problem}
    spec = _PACKAGE_MANAGERS[manager]

    cmd_map = {
        "npm": ["npm", "ci"],
        "go": ["go", "mod", "download"],
        "cargo": ["cargo", "fetch"],
        "maven": ["mvn", "dependency:resolve", "-q"],
        "gradle": ["./gradlew" if (project_root / "gradlew").is_file() else "gradle", "dependencies", "--no-daemon", "-q"],
        "mix": ["mix", "deps.get"],
        "bundler": ["bundle", "install"],
    }

    if manager == "pip":
        try:
            cmd_map["pip"] = _python_install_cmd(project_root)
        except ValueError as e:
            return {"error": str(e)}
    cmd = cmd_map.get(manager)
    if not cmd:
        return {"error": f"Install not implemented for {spec['name']}"}

    r = _run(cmd, cwd=project_root, timeout=300)
    if r.returncode != 0:
        return {"error": r.stderr.strip() or f"{cmd[0]} install failed"}

    return {"ok": True, "manager": manager, "output": r.stdout.strip()[:2000]}


def package_update(
    project_root: Path,
    *,
    package: str | None = None,
    manager: str | None = None,
) -> dict:
    """Update packages.

    Args:
        package: Specific package to update (default: all).
        manager: Package manager to use (default: auto-detect).

    Returns:
        {"ok": True, "output": "..."} or {"error": "..."}
    """
    if not manager:
        manager = _resolve_manager(project_root)
    if not manager:
        return {"error": "No package manager detected"}

    if problem := _unavailable(manager, project_root):
        return {"error": problem}
    spec = _PACKAGE_MANAGERS[manager]

    if manager == "pip":
        try:
            cmd = (
                _pip_cmd(project_root, "install", "--upgrade", package) if package
                else _python_install_cmd(project_root, upgrade=True)
            )
        except ValueError as e:
            return {"error": str(e)}
    elif manager == "npm":
        cmd = ["npm", "update", package] if package else ["npm", "update"]
    elif manager == "go":
        cmd = ["go", "get", "-u", package] if package else ["go", "get", "-u", "./..."]
    elif manager == "cargo":
        cmd = ["cargo", "update"]
        if package:
            cmd.extend(["-p", package])
    else:
        return {"error": f"Update not implemented for {spec['name']}"}

    r = _run(cmd, cwd=project_root, timeout=300)
    if r.returncode != 0:
        return {"error": r.stderr.strip() or "Update failed"}

    return {
        "ok": True,
        "manager": manager,
        "package": package or "all",
        "output": r.stdout.strip()[:2000],
    }
