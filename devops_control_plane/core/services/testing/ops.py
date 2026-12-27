"""
Testing operations — channel-independent service.

Deep test analysis beyond what quality_ops provides: test file
inventory, function counting, coverage configuration detection,
result parsing, test-to-source mapping, and test template generation.

Complements:
- quality_ops.quality_test() — runs test commands
- quality_ops.quality_run() — runs all quality checks

This module focuses on OBSERVATION and INTELLIGENCE about tests
rather than execution.
"""

from __future__ import annotations

import logging
import os
import re
import time
from pathlib import Path
from typing import Any

from devops_control_plane.core.services.audit_helpers import make_auditor

logger = logging.getLogger(__name__)


_audit = make_auditor("testing")


# ═══════════════════════════════════════════════════════════════════
#  Config / Constants
# ═══════════════════════════════════════════════════════════════════


_SKIP_DIRS = frozenset({
    ".git", ".venv", "venv", "node_modules", "__pycache__",
    ".mypy_cache", ".ruff_cache", ".pytest_cache", ".tox",
    "dist", "build", ".eggs", ".terraform", ".pages",
    "htmlcov", ".backup", "state",
})

# Test framework detection patterns
_FRAMEWORK_MARKERS: dict[str, dict[str, Any]] = {
    "pytest": {
        "config_files": ["pyproject.toml", "pytest.ini", "setup.cfg", "tox.ini"],
        "config_key": "pytest",
        "test_pattern": re.compile(r"^test_.*\.py$|^.*_test\.py$"),
        "function_pattern": re.compile(r"^\s*(?:async\s+)?def\s+(test_\w+)", re.MULTILINE),
        "class_pattern": re.compile(r"^\s*class\s+(Test\w+)", re.MULTILINE),
        "dirs": ["tests", "test"],
        "stack": "python",
    },
    "unittest": {
        "config_files": [],
        "test_pattern": re.compile(r"^test_.*\.py$"),
        "function_pattern": re.compile(r"^\s*(?:async\s+)?def\s+(test_\w+)", re.MULTILINE),
        "class_pattern": re.compile(r"^\s*class\s+(Test\w+)", re.MULTILINE),
        "dirs": ["tests", "test"],
        "stack": "python",
    },
    "jest": {
        "config_files": ["jest.config.js", "jest.config.ts", "jest.config.mjs"],
        "config_key": "jest",
        "test_pattern": re.compile(r".*\.(test|spec)\.(js|ts|jsx|tsx)$"),
        "function_pattern": re.compile(r"""(?:it|test)\s*\(\s*['"](.+?)['"]"""),
        "dirs": ["__tests__", "tests", "test", "src"],
        "stack": "node",
    },
    "vitest": {
        "config_files": ["vitest.config.ts", "vitest.config.js", "vite.config.ts"],
        "config_key": "vitest",
        "test_pattern": re.compile(r".*\.(test|spec)\.(js|ts|jsx|tsx)$"),
        "function_pattern": re.compile(r"""(?:it|test)\s*\(\s*['"](.+?)['"]"""),
        "dirs": ["__tests__", "tests", "test", "src"],
        "stack": "node",
    },
    "go_test": {
        "config_files": ["go.mod"],
        "test_pattern": re.compile(r".*_test\.go$"),
        "function_pattern": re.compile(r"^\s*func\s+(Test\w+)", re.MULTILINE),
        "dirs": ["."],
        "stack": "go",
    },
    "cargo_test": {
        "config_files": ["Cargo.toml"],
        # Unit tests live in the source files: only the content tells
        "test_pattern": re.compile(r".*\.rs$"),
        "function_pattern": re.compile(r"^\s*#\[(?:\w+::)*(?:test|rstest)\b", re.MULTILINE),
        "in_source": True,
        "dirs": ["src", "tests"],
        "stack": "rust",
    },
}

# Coverage tool detection
_COVERAGE_CONFIGS: dict[str, dict[str, Any]] = {
    "coverage.py": {
        "config_files": [".coveragerc", "pyproject.toml", "setup.cfg"],
        "config_key": "coverage",
        "command": ["python", "-m", "coverage", "report"],
        "stack": "python",
    },
    "pytest-cov": {
        "config_files": ["pyproject.toml", "pytest.ini"],
        "config_key": "pytest",
        "command": ["python", "-m", "pytest", "--cov", "--cov-report=term-missing", "-q"],
        "stack": "python",
    },
    "istanbul/nyc": {
        "config_files": [".nycrc", ".nycrc.json", ".nycrc.yml"],
        "config_key": "nyc",
        "command": ["npx", "nyc", "report"],
        "stack": "node",
    },
    "c8": {
        "config_files": ["vitest.config.ts"],
        "config_key": "c8",
        "command": ["npx", "c8", "report"],
        "stack": "node",
    },
}


# ═══════════════════════════════════════════════════════════════════
#  Detect: Test framework detection
# ═══════════════════════════════════════════════════════════════════


def testing_status(project_root: Path) -> dict:
    """Detect test frameworks, count test files and functions.

    Returns:
        {
            "has_tests": bool,
            "frameworks": [{name, detected_by, test_dir, stack}, ...],
            "coverage_tools": [{name, config}, ...],
            "stats": {
                test_files, test_functions, test_classes,
                source_files, test_ratio
            },
        }
    """
    frameworks: list[dict] = []
    coverage_tools: list[dict] = []

    # Detect frameworks
    for name, marker in _FRAMEWORK_MARKERS.items():
        detection = _detect_framework(project_root, name, marker)
        if detection:
            frameworks.append(detection)

    # Detect coverage tools
    for name, config in _COVERAGE_CONFIGS.items():
        detection = _detect_coverage_tool(project_root, name, config)
        if detection:
            coverage_tools.append(detection)

    # Count test files and functions
    stats = _count_tests(project_root, frameworks)

    # Build tool ID list from detected frameworks
    _fw_tool_map = {
        "pytest": "pytest",
        "unittest": "pytest",   # pytest runs unittest too
        "jest": "jest",
        "vitest": "vitest",
        "go_test": "go",
        "cargo_test": "cargo",
    }
    tool_ids = list(dict.fromkeys(
        _fw_tool_map[fw["name"]]
        for fw in frameworks
        if fw["name"] in _fw_tool_map
    ))
    from devops_control_plane.core.services.tool_requirements import check_required_tools
    missing = check_required_tools(tool_ids) if tool_ids else []

    return {
        "has_tests": len(frameworks) > 0 and stats["test_files"] > 0,
        "frameworks": frameworks,
        "coverage_tools": coverage_tools,
        "stats": stats,
        "missing_tools": missing,
    }


def _detect_framework(
    project_root: Path, name: str, marker: dict[str, Any]
) -> dict | None:
    """Check if a test framework is configured."""
    detected_by: list[str] = []

    # Check config files
    for cfg_file in marker.get("config_files", []):
        path = project_root / cfg_file
        if path.is_file():
            # Check if the specific key exists (for multi-purpose configs like pyproject.toml)
            config_key = marker.get("config_key")
            if config_key:
                try:
                    content = path.read_text(encoding="utf-8", errors="ignore")
                    if config_key in content:
                        detected_by.append(f"{cfg_file} ({config_key} section)")
                except OSError:
                    pass
            else:
                detected_by.append(cfg_file)

    # Check for test directories
    test_dir = None
    for dir_name in marker.get("dirs", []):
        dir_path = project_root / dir_name
        if dir_path.is_dir():
            # Check if dir contains test files
            pattern = marker["test_pattern"]
            for f in dir_path.rglob("*"):
                if f.is_file() and pattern.match(f.name):
                    test_dir = dir_name
                    detected_by.append(f"{dir_name}/ directory")
                    break

    if not detected_by:
        return None

    return {
        "name": name,
        "detected_by": detected_by,
        "test_dir": test_dir,
        "stack": marker.get("stack", "unknown"),
    }


def _detect_coverage_tool(
    project_root: Path, name: str, config: dict[str, Any]
) -> dict | None:
    """Check if a coverage tool is configured."""
    for cfg_file in config.get("config_files", []):
        path = project_root / cfg_file
        if path.is_file():
            config_key = config.get("config_key")
            if config_key:
                try:
                    content = path.read_text(encoding="utf-8", errors="ignore")
                    if config_key in content:
                        return {
                            "name": name,
                            "config": cfg_file,
                            "stack": config.get("stack"),
                        }
                except OSError:
                    pass
    return None


_SOURCE_EXTS = ("py", "js", "jsx", "ts", "tsx", "go", "rs")


def _source_paths(project_root: Path) -> list[str]:
    """Source files of a project, from the server's index when there is one."""
    from devops_control_plane.core.services.mediator.registrations.index import get_scan_view

    view = get_scan_view()
    if view is not None:
        return [rel for ext in _SOURCE_EXTS for rel in view.files_with_ext(ext)]

    found: list[str] = []
    for dirpath, dirnames, filenames in os.walk(project_root):
        # Prune in place: os.walk won't go into these
        dirnames[:] = [d for d in dirnames if d not in _SKIP_DIRS and not d.startswith(".")]
        for name in filenames:
            if name.rpartition(".")[2] in _SOURCE_EXTS:
                found.append(str((Path(dirpath) / name).relative_to(project_root)))
    return sorted(found)


def _pause_for_requests() -> None:
    """Let the web server answer while this goes through many files."""
    from devops_control_plane.core.services.mediator.work_queue import (
        YIELD_SLEEP,
        current_yield_check,
    )
    if current_yield_check():
        time.sleep(YIELD_SLEEP)


def find_tests(project_root: Path, frameworks: list[dict]) -> tuple[list[dict], int]:
    """Test files of a project, and how many source files it has.

    Returns:
        ([{path, framework, functions, classes, lines}, ...], source files)
    """
    markers = [(fw["name"], _FRAMEWORK_MARKERS[fw["name"]]) for fw in frameworks]
    tests: list[dict] = []
    source_files = 0

    for index, rel in enumerate(_source_paths(project_root)):
        if index % 20 == 19:
            _pause_for_requests()

        name = rel.rpartition("/")[2]
        match = next(((fw, m) for fw, m in markers if m["test_pattern"].match(name)), None)
        if match is None:
            source_files += 1
            continue

        framework, marker = match
        try:
            content = (project_root / rel).read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        functions = len(marker["function_pattern"].findall(content))
        if marker.get("in_source"):
            if "tests" not in rel.split("/")[:-1]:
                source_files += 1
            if not functions:
                continue
        classes = marker.get("class_pattern")
        tests.append({
            "path": rel,
            "framework": framework,
            "functions": functions,
            "classes": len(classes.findall(content)) if classes else 0,
            "lines": len(content.splitlines()),
        })
    return tests, source_files


def _count_tests(project_root: Path, frameworks: list[dict]) -> dict:
    """Count test files, functions, and classes."""
    tests, source_files = find_tests(project_root, frameworks)
    return {
        "test_files": len(tests),
        "test_functions": sum(t["functions"] for t in tests),
        "test_classes": sum(t["classes"] for t in tests),
        "source_files": source_files,
        "test_ratio": round(len(tests) / source_files, 2) if source_files else 0,
        "test_file_paths": [t["path"] for t in tests[:500]],
    }


# ═══════════════════════════════════════════════════════════════════
# Re-exports — backward compatibility
# ═══════════════════════════════════════════════════════════════════

from .run import (  # noqa: F401, E402
    generate_coverage_config,
    generate_test_template,
    run_tests,
    test_coverage,
    test_inventory,
)

