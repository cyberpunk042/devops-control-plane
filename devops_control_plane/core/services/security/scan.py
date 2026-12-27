"""Security scanning — secrets, sensitive files, gitignore analysis."""

from __future__ import annotations

import contextlib
import fnmatch
import logging
import os
from pathlib import Path

from devops_control_plane.core.services.audit_helpers import make_auditor

from .common import (
    _SKIP_DIRS,
    _has_nosec,
    _is_example,
    _patterns_in,
    _should_scan,
)

logger = logging.getLogger(__name__)



_audit = make_auditor("security")

def scan_secrets(
    project_root: Path,
    *,
    max_file_size: int = 512_000,  # 512KB
) -> dict:
    """Scan source code for hardcoded secrets.

    Returns:
        {
            "ok": True,
            "findings": [{
                file, line, pattern, severity, description, match_preview
            }, ...],
            "summary": {total, critical, high, medium, suppressed, examples},
            "files_scanned": int,
            "files_skipped": [files over max_file_size, not checked],
        }

    Made-up values such as AKIAIOSFODNN7EXAMPLE are only counted, in "examples".
    """
    files_skipped: list[str] = []
    findings: list[dict] = []
    files_scanned = 0
    suppressed = examples = 0
    severity_counts = {"critical": 0, "high": 0, "medium": 0}

    for path in _iter_files(project_root):
        if not _should_scan(path, project_root):
            continue

        try:
            size = path.stat().st_size
            if size > max_file_size:
                files_skipped.append(str(path.relative_to(project_root)))
                continue
            if size == 0:
                continue

            content = path.read_text(encoding="utf-8", errors="ignore")
            files_scanned += 1
        except (OSError, UnicodeDecodeError):
            continue

        # ── Yield checkpoint — release GIL for web requests ──
        if files_scanned % 10 == 0:
            try:
                from devops_control_plane.core.services.mediator.work_queue import (
                    YIELD_SLEEP,
                    current_yield_check,
                )
                if current_yield_check():
                    import time as _time
                    _time.sleep(YIELD_SLEEP)
            except ImportError:
                pass

        # Most files match nothing: check them whole before going line by line
        patterns = _patterns_in(content)
        if not patterns:
            continue

        rel_path = str(path.relative_to(project_root))

        lines = content.splitlines()
        for line_num, line in enumerate(lines, 1):
            # Skip comments
            stripped = line.strip()
            if stripped.startswith("#") or stripped.startswith("//") or stripped.startswith("*"):
                continue

            # Inline false-positive suppression: # nosec or // nosec
            if _has_nosec(stripped):
                if any(pattern.search(line) for _, pattern, _, _ in patterns):
                    suppressed += 1
                continue

            example = False
            for name, pattern, severity, description in patterns:
                match = None
                for candidate in pattern.finditer(line):
                    if not _is_example(name, candidate, lines[line_num:line_num + 10]):
                        match = candidate
                        break
                    example = True
                if match:
                    # Redact most of the match for safety
                    raw = match.group(0)
                    preview = raw[:8] + "****" + raw[-4:] if len(raw) > 12 else "****"

                    findings.append({
                        "file": rel_path,
                        "line": line_num,
                        "pattern": name,
                        "severity": severity,
                        "description": description,
                        "match_preview": preview,
                    })
                    severity_counts[severity] = severity_counts.get(severity, 0) + 1
                    break  # One finding per line
            else:
                examples += example

    return {
        "ok": True,
        "findings": findings,
        "summary": {
            "total": len(findings),
            "suppressed": suppressed,
            "examples": examples,
            **severity_counts,
        },
        "files_scanned": files_scanned,
        "files_skipped": files_skipped,
    }


def _iter_files(root: Path) -> list[Path]:
    """List the files under root, hidden ones included.

    The dashboard's file index isn't used: it leaves hidden files out.
    """
    result: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [
            d for d in dirnames
            if d not in _SKIP_DIRS
            and not os.path.exists(os.path.join(dirpath, d, "pyvenv.cfg"))  # virtual environment
            and not os.path.exists(os.path.join(dirpath, d, "CACHEDIR.TAG"))  # cargo's target/
        ]
        result.extend(Path(dirpath) / name for name in filenames)
    return result


# ═══════════════════════════════════════════════════════════════════
#  Detect: Sensitive file detection
# ═══════════════════════════════════════════════════════════════════


def _sensitive_patterns() -> list[list]:
    """Sensitive file patterns — loaded from DataRegistry."""
    from devops_control_plane.core.data import get_registry
    return get_registry().sensitive_files


def detect_sensitive_files(project_root: Path) -> dict:
    """Find sensitive files that might be accidentally tracked.

    Returns:
        {
            "files": [{path, pattern, description, gitignored}, ...],
            "count": int,
        }
    """
    found: list[dict] = []

    # Load .gitignore patterns (simplified check)
    gitignore_path = project_root / ".gitignore"
    gitignore_content = ""
    if gitignore_path.is_file():
        with contextlib.suppress(OSError):
            gitignore_content = gitignore_path.read_text(encoding="utf-8")

    # Collect all project files once for pattern matching
    all_files = [(path, str(path.relative_to(project_root))) for path in _iter_files(project_root)]

    for pattern_idx, (pattern, description) in enumerate(_sensitive_patterns()):
        # ── Yield checkpoint — release GIL for web requests ──
        if pattern_idx % 20 == 0 and pattern_idx > 0:
            try:
                from devops_control_plane.core.services.mediator.work_queue import (
                    YIELD_SLEEP,
                    current_yield_check,
                )
                if current_yield_check():
                    import time as _time
                    _time.sleep(YIELD_SLEEP)
            except ImportError:
                pass

        for match, rel in all_files:
            if fnmatch.fnmatch(match.name, pattern) or fnmatch.fnmatch(rel, pattern):
                # Simple gitignore check (not fully spec-compliant, but practical)
                gitignored = _is_gitignored(rel, pattern, gitignore_content)

                found.append({
                    "path": rel,
                    "pattern": pattern,
                    "description": description,
                    "gitignored": gitignored,
                })

    return {
        "files": found,
        "count": len(found),
        "unprotected": sum(1 for f in found if not f["gitignored"]),
    }


def _is_gitignored(rel_path: str, pattern: str, gitignore_content: str) -> bool:
    """Simple check if a file matches any .gitignore rule."""
    name = rel_path.rsplit("/", 1)[-1] if "/" in rel_path else rel_path

    for line in gitignore_content.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue

        # Direct name match
        if line == name:
            return True
        # Extension match (e.g. *.pem)
        if line.startswith("*."):
            ext = line[1:]  # .pem
            if name.endswith(ext):
                return True
        # Path match
        if line.rstrip("/") in rel_path:
            return True

    return False


# ═══════════════════════════════════════════════════════════════════
#  Observe: Gitignore analysis
# ═══════════════════════════════════════════════════════════════════


def _gitignore_catalog() -> dict:
    """Gitignore patterns — loaded from DataRegistry."""
    from devops_control_plane.core.data import get_registry
    return get_registry().gitignore_patterns


def _stack_patterns(stack_names: list[str] | None) -> dict[str, list[str]]:
    """Patterns to ignore for some stacks, by language: python-flask → python.

    A build tool can add its own to those of its language: java-gradle → java.
    """
    catalog = _gitignore_catalog()["stacks"]
    found: dict[str, list[str]] = {}
    for stack in stack_names or []:
        base = stack.split("-")[0]
        for key, patterns in catalog.items():
            if stack == key or stack.startswith(f"{key}-"):
                known = found.setdefault(base, [])
                known.extend(p for p in patterns if p not in known)
    return found


def gitignore_analysis(project_root: Path, *, stack_names: list[str] | None = None) -> dict:
    """Analyze .gitignore completeness for detected stacks.

    Returns:
        {
            "exists": bool,
            "current_patterns": int,
            "missing_patterns": [{pattern, category, reason}, ...],
            "coverage": float (0-1),
        }
    """
    gitignore_path = project_root / ".gitignore"

    if not gitignore_path.is_file():
        return {
            "exists": False,
            "current_patterns": 0,
            "missing_patterns": [],
            "coverage": 0.0,
        }

    try:
        content = gitignore_path.read_text(encoding="utf-8")
    except OSError:
        return {"exists": False, "current_patterns": 0, "missing_patterns": [], "coverage": 0.0}

    current_lines = {
        line.strip()
        for line in content.splitlines()
        if line.strip() and not line.strip().startswith("#")
    }

    # Build expected patterns
    expected: list[tuple[str, str, str]] = []  # (pattern, category, reason)

    for pattern in _gitignore_catalog()["universal"]:
        expected.append((pattern, "security", "Universal security pattern"))

    seen: set[str] = set()
    for base, patterns in _stack_patterns(stack_names).items():
        for p in patterns:
            if p not in seen:
                seen.add(p)
                expected.append((p, base, f"Required for {base} projects"))

    # Check which are missing
    missing: list[dict] = []
    covered = 0
    for pattern, category, reason in expected:
        # Check if pattern or close variant exists
        if pattern in current_lines or pattern.rstrip("/") in current_lines or any(pattern.rstrip("/") in cl for cl in current_lines):
            covered += 1
        else:
            missing.append({"pattern": pattern, "category": category, "reason": reason})

    total = len(expected) if expected else 1
    coverage = covered / total

    return {
        "exists": True,
        "current_patterns": len(current_lines),
        "missing_patterns": missing,
        "missing_count": len(missing),
        "coverage": round(coverage, 2),
    }


# ═══════════════════════════════════════════════════════════════════
#  Facilitate: Gitignore generation
# ═══════════════════════════════════════════════════════════════════


def generate_gitignore(
    project_root: Path,
    stack_names: list[str],
) -> dict:
    """Generate a comprehensive .gitignore from detected stacks.

    Returns:
        {"ok": True, "file": {path, content, ...}}
    """
    from devops_control_plane.core.models.template import GeneratedFile

    sections: list[str] = []

    # Security section
    sections.append("# ── Security ─────────────────────────────────────────────────────────")
    sections.append(".env")
    sections.append(".env.*")
    sections.append("!.env.example")
    sections.append("!.env.sample")
    sections.append("*.pem")
    sections.append("*.key")
    sections.append("*.p12")
    sections.append("")

    # OS section
    sections.append("# ── OS ───────────────────────────────────────────────────────────────")
    sections.append(".DS_Store")
    sections.append("Thumbs.db")
    sections.append("")

    # Editor swap files section
    sections.append("# ── Editor ──────────────────────────────────────────────────────────")
    sections.append("*.swp")
    sections.append("*.swo")
    sections.append("*~")
    sections.append("")

    # Stack sections
    for base, patterns in _stack_patterns(stack_names).items():
        sections.append(f"# ── {base.title()} {'─' * (60 - len(base))}")
        for p in patterns:
            sections.append(p)
        sections.append("")

    content = "\n".join(sections) + "\n"

    file_data = GeneratedFile(
        path=".gitignore",
        content=content,
        overwrite=False,
        reason=f"Generated .gitignore for stacks: {', '.join(stack_names)}",
    )

    return {"ok": True, "file": file_data.model_dump()}
