"""
Documentation operations — channel-independent service.

Analyzes project documentation health: README presence per module,
API spec detection, documentation file inventory, link validation,
and changelog generation from git log.

Complements existing:
- pages_engine.py (builds and deploys doc sites)
- md_transforms.py (markdown transformations)
"""

from __future__ import annotations

import logging
import os
import re
from pathlib import Path
from typing import Any
from urllib.parse import unquote

logger = logging.getLogger(__name__)


# ═══════════════════════════════════════════════════════════════════
#  Detect: Documentation inventory
# ═══════════════════════════════════════════════════════════════════


_DOC_EXTENSIONS = frozenset({
    ".md", ".rst", ".txt", ".adoc", ".asciidoc", ".textile",
})

_DOC_DIRS = frozenset({
    "docs", "doc", "documentation", "wiki",
})

def _api_spec_files() -> list[list]:
    """API spec file detection patterns — loaded from DataRegistry."""
    from devops_control_plane.core.data import get_registry
    return get_registry().api_spec_files

_SKIP_DIRS = frozenset({
    ".git", ".venv", "venv", "node_modules", "__pycache__",
    ".mypy_cache", ".ruff_cache", ".pytest_cache", ".tox",
    "dist", "build", ".eggs", ".terraform", ".pages",
    "htmlcov", ".backup", "state",
})


def docs_status(project_root: Path) -> dict:
    """Comprehensive documentation status.

    Returns:
        {
            "readme": {exists, path, size, headings},
            "doc_dirs": [{name, file_count, total_size}, ...],
            "doc_files": int,
            "api_specs": [{file, type, format}, ...],
            "changelog": {exists, path},
            "license": {exists, path},
            "contributing": {exists, path},
        }
    """
    result: dict[str, Any] = {}

    # README
    readme = _find_readme(project_root)
    if readme:
        headings = _extract_headings(readme)
        result["readme"] = {
            "exists": True,
            "path": str(readme.relative_to(project_root)),
            "size": readme.stat().st_size,
            "lines": len(readme.read_text(encoding="utf-8", errors="ignore").splitlines()),
            "headings": headings[:10],
        }
    else:
        result["readme"] = {"exists": False}

    # Doc directories
    from devops_control_plane.core.services.mediator.registrations.index import get_scan_view
    view = get_scan_view()

    doc_dirs: list[dict] = []
    for dir_name in _DOC_DIRS:
        dir_path = project_root / dir_name
        if view is not None:
            if not view.dir_exists(dir_name):
                continue
            dir_files = view.files_in_dir(dir_name, recursive=True)
            doc_files = [
                f for f in dir_files
                if "." + f.rsplit(".", 1)[-1] in _DOC_EXTENSIONS
            ] if dir_files else []
            # Compute sizes from disk (ScanView doesn't store size reliably)
            total_size = sum(
                (project_root / f).stat().st_size
                for f in dir_files
                if (project_root / f).is_file()
            )
            doc_dirs.append({
                "name": dir_name,
                "file_count": len(dir_files),
                "doc_count": len(doc_files),
                "total_size": total_size,
            })
        elif dir_path.is_dir():
            all_files: list[Path] = []
            for dirpath, dirnames, filenames in os.walk(dir_path):
                dirnames[:] = [
                    d for d in dirnames
                    if d not in _SKIP_DIRS and not d.startswith(".")
                ]
                for fname in filenames:
                    all_files.append(Path(dirpath) / fname)
            doc_files_p = [f for f in all_files if f.suffix.lower() in _DOC_EXTENSIONS]
            total_size = sum(f.stat().st_size for f in all_files)
            doc_dirs.append({
                "name": dir_name,
                "file_count": len(all_files),
                "doc_count": len(doc_files_p),
                "total_size": total_size,
            })
    result["doc_dirs"] = doc_dirs

    # Total doc files at root level
    root_docs = [
        f for f in project_root.iterdir()
        if f.is_file() and f.suffix.lower() in _DOC_EXTENSIONS
    ]
    result["root_doc_files"] = len(root_docs)

    # API specs
    result["api_specs"] = _detect_api_specs(project_root)

    # Key documentation files
    for name, patterns in [
        ("changelog", ["CHANGELOG.md", "CHANGELOG", "CHANGES.md", "HISTORY.md"]),
        ("license", ["LICENSE", "LICENSE.md", "LICENSE.txt", "LICENCE"]),
        ("contributing", ["CONTRIBUTING.md", "CONTRIBUTING", "CONTRIBUTE.md"]),
        ("code_of_conduct", ["CODE_OF_CONDUCT.md"]),
        ("security_policy", ["SECURITY.md"]),
    ]:
        found = None
        for pattern in patterns:
            path = project_root / pattern
            if path.is_file():
                found = str(path.relative_to(project_root))
                break
        result[name] = {"exists": found is not None, "path": found}

    from devops_control_plane.core.services.tool_requirements import check_required_tools
    result["missing_tools"] = check_required_tools(["git"])

    return result


def _find_readme(project_root: Path) -> Path | None:
    """Find the README file, in any letter case."""
    wanted = ("readme.md", "readme.rst", "readme.txt", "readme")
    try:
        found = {p.name.lower(): p for p in project_root.iterdir() if p.name.lower() in wanted}
    except OSError:
        return None
    return next((found[n] for n in wanted if n in found and found[n].is_file()), None)


def _extract_headings(path: Path) -> list[dict]:
    """Extract markdown headings from a file."""
    try:
        content = path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return []

    headings: list[dict] = []
    for line in content.splitlines():
        match = re.match(r"^(#{1,6})\s+(.+)$", line.strip())
        if match:
            headings.append({
                "level": len(match.group(1)),
                "text": match.group(2).strip(),
            })
    return headings


def _detect_api_specs(project_root: Path) -> list[dict]:
    """Detect API specification files."""
    found: list[dict] = []

    for filename, spec_type, spec_format in _api_spec_files():
        if "*" in filename:
            # Check root + common API dirs only, not full rglob
            for check_dir in (project_root, project_root / "api", project_root / "docs"):
                if not check_dir.is_dir():
                    continue
                import fnmatch
                for f in check_dir.iterdir():
                    if f.is_file() and fnmatch.fnmatch(f.name, filename):
                        rel = str(f.relative_to(project_root))
                        found.append({
                            "file": rel,
                            "type": spec_type,
                            "format": spec_format,
                        })
        else:
            path = project_root / filename
            if path.is_file():
                found.append({
                    "file": filename,
                    "type": spec_type,
                    "format": spec_format,
                })

    return found


# ═══════════════════════════════════════════════════════════════════
#  Observe: Per-module documentation coverage
# ═══════════════════════════════════════════════════════════════════


def docs_coverage(project_root: Path) -> dict:
    """Check documentation coverage per detected module.

    Returns:
        {
            "modules": [{
                name, path, has_readme, readme_path,
                doc_files, has_api_spec
            }, ...],
            "coverage": float (0-1),
            "total": int,
            "documented": int,
        }
    """
    modules: list[dict] = []

    try:
        from devops_control_plane.core.config.loader import load_project
        from devops_control_plane.core.config.stack_loader import discover_stacks
        from devops_control_plane.core.services.detection import detect_modules

        project = load_project(project_root / "project.yml")
        stacks = discover_stacks()
        detection = detect_modules(project, project_root, stacks)

        for module in detection.modules:
            mod_path = project_root / module.path if module.path != "." else project_root
            # A documentation module doesn't need a README about itself
            has_readme = (
                _find_readme(mod_path) is not None or module.effective_stack == "markdown"
            )

            # Count doc files in module directory
            doc_count = 0
            from devops_control_plane.core.services.mediator.registrations.index import (
                get_scan_view,
            )
            view = get_scan_view()

            if view is not None and module.path != ".":
                mod_files = view.files_in_dir(module.path, recursive=True)
                doc_count = sum(
                    1 for f in mod_files
                    if "." + f.rsplit(".", 1)[-1] in _DOC_EXTENSIONS
                )
            elif mod_path.is_dir():
                for _dirpath, dirnames, filenames in os.walk(mod_path):
                    dirnames[:] = [
                        d for d in dirnames
                        if d not in _SKIP_DIRS and not d.startswith(".")
                    ]
                    for fname in filenames:
                        if Path(fname).suffix.lower() in _DOC_EXTENSIONS:
                            doc_count += 1

            modules.append({
                "name": module.name,
                "path": module.path,
                "stack": module.effective_stack,
                "has_readme": has_readme,
                "doc_files": doc_count,
            })

    except Exception as e:
        logger.debug("Module detection failed: %s", e)
        # Fallback: check root only
        has_readme = _find_readme(project_root) is not None
        modules.append({
            "name": project_root.name,
            "path": ".",
            "stack": None,
            "has_readme": has_readme,
            "doc_files": 0,
        })

    documented = sum(1 for m in modules if m["has_readme"])
    total = len(modules)
    coverage = documented / total if total > 0 else 0

    return {
        "modules": modules,
        "coverage": round(coverage, 2),
        "total": total,
        "documented": documented,
    }


# ═══════════════════════════════════════════════════════════════════
#  Observe: Link validation
# ═══════════════════════════════════════════════════════════════════


# [text](target "title"), where the target may hold one level of parentheses.
# Not `[text](target)`: a link inside inline code is an example.
_LINK_PATTERN = re.compile(
    r"(?:`[^`]*`)|\[([^\]]*)\]\((<[^>]+>|(?:[^()\s]|\([^()\s]*\))+)(?:\s+[\"'(][^)]*)?\)"
)
_HEADING_PATTERN = re.compile(r"^ {0,3}#{1,6}\s+(.+?)\s*#*$")
_HTML_ID_PATTERN = re.compile(r"""<\w+[^>]*\s(?:id|name)=["']([^"']+)["']""")


def check_links(project_root: Path, *, file_path: str | None = None) -> dict:
    """Check for broken internal links in markdown files.

    Only checks internal links (relative paths and anchors).
    Does NOT check external URLs (no network requests).

    Returns:
        {
            "files_checked": int,
            "total_links": int,
            "broken": [{file, line, link, reason}, ...],
            "outside": same as broken, for links to files that aren't there but
                       lie outside the project, such as another repository,
            "ok": bool,
        }
    """
    broken: list[dict] = []
    outside: list[dict] = []
    total_links = 0
    files_checked = 0

    if file_path:
        target = project_root / file_path
        if target.is_file():
            files = [target]
        else:
            return {"error": f"File not found: {file_path}"}
    else:
        files = _collect_md_files(project_root)

    for md_file in files:
        try:
            content = md_file.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue

        files_checked += 1
        rel_path = str(md_file.relative_to(project_root))
        lines = _without_code(content)
        anchors = _anchors(lines)

        for line_num, line in enumerate(lines, 1):
            for match in _LINK_PATTERN.finditer(line):
                link_target = match.group(2)
                if not link_target:  # inline code
                    continue
                total_links += 1
                problem = _link_problem(link_target, md_file, project_root, anchors)
                if problem:
                    found, reason = problem
                    (outside if found == "outside" else broken).append({
                        "file": rel_path,
                        "line": line_num,
                        "link": link_target,
                        "text": match.group(1),
                        "reason": reason,
                    })

    return {
        "files_checked": files_checked,
        "total_links": total_links,
        "broken": broken,
        "broken_count": len(broken),
        "outside": outside,
        "ok": len(broken) == 0,
    }


def _link_problem(
    link: str, md_file: Path, project_root: Path, anchors: set[str],
) -> tuple[str, str] | None:
    """What's wrong with a link: ("broken" or "outside", reason), or None."""
    link = link.strip().strip("<>")
    if link.startswith("file:"):
        return "outside", "Path on one computer"
    if re.match(r"[a-zA-Z][a-zA-Z0-9+.-]+:", link):  # https:, mailto:, data:…
        return None

    path, _, anchor = link.partition("#")
    path = unquote(path.partition("?")[0])
    if not path:
        if not anchor or unquote(anchor).lower() in anchors:
            return None
        return "broken", "Anchor not found in file"

    # GitHub reads a leading slash as the root of the repository
    target = project_root / path.lstrip("/") if path.startswith("/") else md_file.parent / path
    if target.exists():
        return None
    if not Path(os.path.normpath(target)).is_relative_to(project_root):
        return "outside", f"Outside the project: {path}"
    return "broken", f"File not found: {path}"


def _without_code(content: str) -> list[str]:
    """Lines of a Markdown file, with code left blank: links in it are examples."""
    lines: list[str] = []
    fence = ""
    for line in content.splitlines():
        marker = re.match(r"\s*(`{3,}|~{3,})", line)
        if fence:
            if marker and marker.group(1).startswith(fence):
                fence = ""
            lines.append("")
        elif marker:
            fence = marker.group(1)
            lines.append("")
        else:
            lines.append(line)
    return lines


def _anchors(lines: list[str]) -> set[str]:
    """Anchors a Markdown file defines: its headings, and ids set in HTML."""
    anchors: set[str] = set()
    seen: dict[str, int] = {}
    for line in lines:
        anchors.update(i.lower() for i in _HTML_ID_PATTERN.findall(line))
        heading = _HEADING_PATTERN.match(line)
        if not heading:
            continue
        anchor = _heading_to_anchor(heading.group(1))
        count = seen.get(anchor, 0)
        seen[anchor] = count + 1
        anchors.add(f"{anchor}-{count}" if count else anchor)
    return anchors


def _heading_to_anchor(text: str) -> str:
    """Convert heading text to a GitHub-style anchor."""
    text = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", text)  # keep the text of links
    text = re.sub(r"<[^>]+>", "", text).strip().lower()
    return re.sub(r"[^\w\s-]", "", text).replace(" ", "-")


def _collect_md_files(project_root: Path) -> list[Path]:
    """Collect all markdown files, respecting skip dirs."""
    from devops_control_plane.core.services.mediator.registrations.index import get_scan_view
    view = get_scan_view()

    if view is not None:
        md_paths = view.files_with_ext("md")
        return [project_root / p for p in md_paths]


    files: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(project_root):
        dirnames[:] = [
            d for d in dirnames
            if d not in _SKIP_DIRS and not d.startswith(".")
        ]
        for fname in filenames:
            if fname.endswith(".md"):
                files.append(Path(dirpath) / fname)
    return files


# ═══════════════════════════════════════════════════════════════════
# Re-exports — backward compatibility
# ═══════════════════════════════════════════════════════════════════

from .generate import (  # noqa: F401, E402
    generate_changelog,
    generate_readme,
)

