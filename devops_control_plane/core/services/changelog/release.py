"""
Release a version: changelog, version files, commit and tag.

Everything is checked before the first file changes, and nothing is pushed.
"""

from __future__ import annotations

import json
import re
import subprocess
import tomllib
from dataclasses import dataclass, field
from datetime import date as calendar_date
from pathlib import Path

from devops_control_plane.core.services.artifacts.version import bump_version, resolve_version
from devops_control_plane.core.services.audit_helpers import make_auditor
from devops_control_plane.core.services.changelog.engine import (
    CHANGELOG_FILE,
    ChangelogError,
    load_changelog,
    release_text,
    suggested_bump,
)
from devops_control_plane.core.services.changelog.models import Changelog
from devops_control_plane.core.services.git.ops import run_git
from devops_control_plane.core.services.text_file import read_text, replace_text

_audit = make_auditor("changelog")

_VERSION_RE = re.compile(r"\d+(\.\d+)*[0-9A-Za-z.+-]*")
_SEMVER_RE = re.compile(r"\d+\.\d+\.\d+(-[0-9A-Za-z.-]+)?(\+[0-9A-Za-z.-]+)?")
_PRERELEASE_RE = re.compile(r"(\d+(?:\.\d+)*[-.]?(?:a|b|rc|alpha|beta|dev|post|pre)[.-]?)(\d+)", re.IGNORECASE)


@dataclass
class ReleasePlan:
    """What a release would do."""

    version: str
    tag: str
    current: str  # the version before, "" if no file says it
    files: dict[str, str] = field(default_factory=dict)  # new content, by path
    commit: bool = True
    create_tag: bool = True


# ── Which version ───────────────────────────────────────────────────


def _tags(project_root: Path) -> list[str]:
    try:
        result = run_git("tag", "--list", cwd=project_root)
    except (OSError, subprocess.TimeoutExpired):
        return []
    return result.stdout.split() if result.returncode == 0 else []


def current_version(project_root: Path) -> str:
    """The version that the project's files say, or else the last tag. "" if none does."""
    version, source = resolve_version(project_root)
    return "" if source in ("git hash", "fallback") else version


def suggest_version(project_root: Path, changelog: Changelog | None) -> tuple[str, str]:
    """The next version, and why: "major", "minor", "patch" or a few words."""
    current = current_version(project_root) or (changelog and changelog.latest_version) or ""
    if not current:
        return "0.1.0", "first release"
    tags = _tags(project_root)
    released = bool(changelog and changelog.section(current)) or bool({current, f"v{current}"} & set(tags))
    if not released:
        return current, "not released yet"
    if match := _PRERELEASE_RE.fullmatch(current):
        return f"{match[1]}{int(match[2]) + 1}", "pre-release"
    bump = suggested_bump(changelog.unreleased if changelog else None)
    # Before 1.0.0, a breaking change doesn't make it 1.0.0
    if bump == "major" and current.startswith("0."):
        bump = "minor"
    return bump_version(current, bump), bump


# ── Version files ───────────────────────────────────────────────────


def _set_toml_version(text: str, table: str, version: str) -> str:
    """Change ``version`` in a table of a TOML file, and nothing else."""
    lines = text.splitlines(keepends=True)
    inside = False
    for i, line in enumerate(lines):
        if re.match(r"\s*\[", line):
            inside = line.split("#")[0].strip() == f"[{table}]"
        elif inside and (match := re.match(r"""(\s*version\s*=\s*)(["'])[^"']*\2""", line)):
            lines[i] = f"{match[1]}{match[2]}{version}{match[2]}{line[match.end():]}"
            break
    return "".join(lines)


def _python_files(root: Path, version: str) -> dict[str, str]:
    path = root / "pyproject.toml"
    if not path.is_file():
        return {}
    text = read_text(path)
    data = tomllib.loads(text)
    files = {}
    for table, section in (("project", data.get("project", {})),
                           ("tool.poetry", data.get("tool", {}).get("poetry", {}))):
        if isinstance(section.get("version"), str):
            old = section["version"]
            text = _set_toml_version(text, table, version)
            files["pyproject.toml"] = text
            # __version__ = "…", when it says the same as pyproject.toml
            pattern = re.compile(rf"""^(__version__\s*(?::\s*str\s*)?=\s*)(["']){re.escape(old)}\2""", re.MULTILINE)
            for init in sorted({*root.glob("*/__init__.py"), *root.glob("src/*/__init__.py")}):
                source = read_text(init)
                changed = pattern.sub(rf"\g<1>\g<2>{version}\g<2>", source, count=1)
                if changed != source:
                    files[init.relative_to(root).as_posix()] = changed
    return files


def _node_files(root: Path, version: str) -> dict[str, str]:
    path = root / "package.json"
    if not path.is_file():
        return {}
    text = read_text(path)
    if not isinstance(json.loads(text).get("version"), str):
        return {}
    if not _SEMVER_RE.fullmatch(version):
        raise ChangelogError(f"npm doesn't accept the version {version}. Write it as 1.2.3 or 1.2.3-beta.1")

    def with_version(source: str, *places: str) -> str:
        data = json.loads(source)
        data["version"] = version
        for place in places:
            if "version" in data.get("packages", {}).get(place, {}):
                data["packages"][place]["version"] = version
        indent = re.search(r"\n([ \t]+)", source)
        result = json.dumps(data, indent=indent[1] if indent else 2, ensure_ascii=False)
        if "\r\n" in source:
            result = result.replace("\n", "\r\n")
        return result + source[len(source.rstrip()):]

    files = {"package.json": with_version(text)}
    lock = root / "package-lock.json"
    if lock.is_file():
        files["package-lock.json"] = with_version(read_text(lock), "")
    return files


def _rust_files(root: Path, version: str) -> dict[str, str]:
    path = root / "Cargo.toml"
    if not path.is_file():
        return {}
    text = read_text(path)
    package = tomllib.loads(text).get("package", {})
    if not isinstance(package.get("version"), str):
        return {}
    if not _SEMVER_RE.fullmatch(version):
        raise ChangelogError(f"Cargo doesn't accept the version {version}. Write it as 1.2.3 or 1.2.3-beta.1")
    files = {"Cargo.toml": _set_toml_version(text, "package", version)}
    lock = root / "Cargo.lock"
    if lock.is_file():
        source = read_text(lock)
        name = re.escape(package["name"])
        files["Cargo.lock"] = re.sub(
            rf'(\[\[package\]\]\r?\nname = "{name}"\r?\nversion = ")[^"]*(?="\r?\n(?!source))',
            rf"\g<1>{version}", source, count=1,
        )
    return files


def _version_files(root: Path, version: str) -> dict[str, str]:
    """The files that say the version, with the new one."""
    try:
        files = {**_python_files(root, version), **_node_files(root, version), **_rust_files(root, version)}
    except (OSError, ValueError, AttributeError) as e:
        raise ChangelogError(f"Can't change the version in the project's files: {e}") from e
    return {path: text for path, text in files.items() if text != read_text(root / path)}


# ── The release ─────────────────────────────────────────────────────


def plan_release(
    project_root: Path,
    version: str = "",
    *,
    date: str = "",
    bump: bool = True,
    commit: bool = True,
    tag: bool = True,
) -> ReleasePlan:
    """Prepare a release, and check that it can be done. Changes nothing.

    Args:
        project_root: Project root directory.
        version: The version (default: the one ``suggest_version`` gives).
        date: Its date, as YYYY-MM-DD (default: today).
        bump: Write the version in pyproject.toml, package.json and Cargo.toml.
        commit: Commit the files.
        tag: Create the tag v<version>. Needs the commit.

    Raises:
        ChangelogError: The release can't be done.
    """
    changelog = load_changelog(project_root)
    if changelog is None:
        raise ChangelogError(f"There is no {CHANGELOG_FILE}")
    version = version.strip().removeprefix("v") or suggest_version(project_root, changelog)[0]
    if not _VERSION_RE.fullmatch(version):
        raise ChangelogError(f"Not a version: {version}")
    if date:
        try:
            calendar_date.fromisoformat(date)
        except ValueError:
            raise ChangelogError(f"Not a date: {date}. Write it as YYYY-MM-DD") from None

    text = release_text(changelog, version, date=date)
    path = project_root / CHANGELOG_FILE
    if "\r\n" in read_text(path):
        text = text.replace("\n", "\r\n")
    plan = ReleasePlan(
        version=version, tag=f"v{version}", current=current_version(project_root),
        files={CHANGELOG_FILE: text}, commit=commit, create_tag=tag and commit,
    )
    if bump:
        plan.files.update(_version_files(project_root, version))
    if tag and not commit:
        raise ChangelogError("A tag needs the commit: without it, it would name the version before")
    if commit:
        _check_repository(project_root, plan)
    return plan


def _check_repository(project_root: Path, plan: ReleasePlan) -> None:
    try:
        inside = run_git("rev-parse", "--is-inside-work-tree", cwd=project_root)
        if inside.returncode != 0:
            raise ChangelogError("This isn't a git repository: release without commit and tag")
        if plan.create_tag:
            if run_git("check-ref-format", f"refs/tags/{plan.tag}", cwd=project_root).returncode != 0:
                raise ChangelogError(f"git doesn't accept the tag {plan.tag}")
            if plan.tag in _tags(project_root):
                raise ChangelogError(f"The tag {plan.tag} already exists")
        # Entries are often written just before a release. A version file with other changes is a mistake
        others = [path for path in plan.files if path != CHANGELOG_FILE]
        if others:
            status = run_git("status", "--porcelain", "--", *others, cwd=project_root)
            if changed := [line[3:] for line in status.stdout.splitlines()]:
                raise ChangelogError(
                    f"Commit your changes first, or they would go in the release: {', '.join(changed)}"
                )
    except (OSError, subprocess.TimeoutExpired) as e:
        raise ChangelogError(f"git doesn't answer: {e}") from e


def make_release(project_root: Path, plan: ReleasePlan) -> dict:
    """Write the files, commit them and create the tag. Nothing is pushed.

    Only the files of the release are committed. If the commit fails, there is
    no tag, and the files are put back as they were.

    Returns:
        {"ok": True, "version", "files", "commit", "tag"} or {"error": "..."}
    """
    before = {path: read_text(project_root / path) for path in plan.files}
    new_to_git = False
    result: dict = {
        "ok": True, "version": plan.version, "files": list(plan.files), "commit": "", "tag": "",
    }
    try:
        for path, text in plan.files.items():
            replace_text(project_root / path, text)
        if plan.commit:
            # Files that git doesn't know yet can't be committed by name
            new_to_git = run_git(
                "ls-files", "--error-unmatch", "--", CHANGELOG_FILE, cwd=project_root,
            ).returncode != 0
            added = run_git("add", "--intent-to-add", "--", *plan.files, cwd=project_root)
            done = added if added.returncode != 0 else run_git(
                "commit", "-m", f"chore(release): {plan.tag}", "--", *plan.files,
                cwd=project_root, timeout=300,  # hooks can run tests
            )
            if done.returncode != 0:
                raise ChangelogError((done.stderr or done.stdout).strip() or "git commit failed")
            result["commit"] = run_git("rev-parse", "--short", "HEAD", cwd=project_root).stdout.strip()
    except (ChangelogError, OSError, subprocess.TimeoutExpired) as e:
        for path, text in before.items():
            replace_text(project_root / path, text)
        if new_to_git:
            run_git("reset", "--quiet", "--", CHANGELOG_FILE, cwd=project_root)
        return {"error": f"The release was not made, and the files are as before. {e}"}

    if plan.create_tag:
        try:
            tagged = run_git("tag", "-a", plan.tag, "-m", f"Release {plan.tag}", cwd=project_root)
            error = tagged.stderr.strip() if tagged.returncode != 0 else ""
        except (OSError, subprocess.TimeoutExpired) as e:
            error = str(e)
        if error:
            result["tag_error"] = error
        else:
            result["tag"] = plan.tag
    _audit("🏷️ Release", f"{plan.version} ({len(plan.files)} files)", action="released",
           target=plan.version, detail={"files": result["files"], "tag": result["tag"]})
    return result
