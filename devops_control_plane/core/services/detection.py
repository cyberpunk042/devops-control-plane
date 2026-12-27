"""
Detection service — discover modules and match stacks.

This is the core intelligence layer that looks at a project's filesystem
and determines what's there. It matches directories against stack
detection rules and enriches module references with discovered state.

Pure logic — no side effects, no persistence.
"""

from __future__ import annotations

import logging
import os
import re
from dataclasses import dataclass, field
from pathlib import Path

from devops_control_plane.core.models.module import Module
from devops_control_plane.core.models.project import ModuleRef, Project
from devops_control_plane.core.models.stack import DetectionRule, Stack

logger = logging.getLogger(__name__)


@dataclass
class DetectionResult:
    """Result of detecting modules in a project."""

    modules: list[Module] = field(default_factory=list)
    unmatched_refs: list[str] = field(default_factory=list)  # declared but path missing
    extra_detections: list[Module] = field(default_factory=list)  # found but undeclared

    @property
    def total_detected(self) -> int:
        return sum(1 for m in self.modules if m.detected)

    @property
    def total_modules(self) -> int:
        return len(self.modules)

    def get_module(self, name: str) -> Module | None:
        for m in self.modules:
            if m.name == name:
                return m
        return None

    def to_dict(self) -> dict:
        return {
            "total": self.total_modules,
            "detected": self.total_detected,
            "unmatched": self.unmatched_refs,
            "modules": [m.model_dump(mode="json") for m in self.modules],
            "extra_detections": [m.model_dump(mode="json") for m in self.extra_detections],
        }


def _contains(path: Path, text: str, *, ignore_case: bool = False) -> bool:
    """Whether a file exists, can be read and contains the text."""
    if not path.is_file():
        return False
    try:
        content = path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return False
    if ignore_case:
        return text.lower() in content.lower()
    return text in content


def _entries(directory: Path) -> set[str]:
    """Names of what a directory holds. Listing it once is faster than testing each name."""
    try:
        return set(os.listdir(directory))
    except OSError:
        return set()


def _rule_matches(directory: Path, rule: DetectionRule, entries: set[str]) -> bool:
    """Whether a directory meets every part of a detection rule."""
    def exists(name: str) -> bool:
        return name in entries or ("/" in name and (directory / name).exists())

    if not (
        rule.files_any_of
        or rule.files_all_of
        or rule.content_contains
        or rule.content_any_of
    ):
        return False

    if rule.files_any_of and not any(
        exists(f) for f in rule.files_any_of
    ):
        return False

    if not all(exists(f) for f in rule.files_all_of):
        return False

    if not all(
        exists(f) and _contains(directory / f, text)
        for f, text in rule.content_contains.items()
    ):
        return False

    return not rule.content_any_of or any(
        exists(f) and _contains(directory / f, text, ignore_case=True)
        for f, text in rule.content_any_of.items()
    )


# Files that go along with the text of a documentation folder
_MEDIA_SUFFIXES = frozenset({
    ".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp", ".ico", ".pdf", ".mp4", ".webm",
})

# Folders that hold dependencies, build output or samples, not modules
_NOT_MODULES = frozenset({
    "node_modules", "vendor", "venv", "env", "__pycache__", "site-packages",
    "dist", "build", "target", "out", "bin", "obj", "htmlcov",
    "test", "tests", "fixtures", "testdata", "example", "examples", "templates",
})

_DOC_DIRS = frozenset({"docs", "doc", "documentation", "wiki"})

# Enough files to tell what a folder mostly holds
_MAX_FILES_COUNTED = 2000


def _is_mostly(directory: Path, suffixes: list[str]) -> bool:
    """Whether more than half of a directory's files end with these suffixes.

    Images don't count, and neither do hidden or generated folders.
    """
    if not suffixes:
        return False
    matching = total = 0
    for _, dirnames, filenames in os.walk(directory):
        dirnames[:] = [d for d in dirnames if not d.startswith(".") and d not in _NOT_MODULES]
        for name in filenames:
            suffix = Path(name).suffix.lower()
            if name.startswith(".") or suffix in _MEDIA_SUFFIXES:
                continue
            total += 1
            matching += suffix in suffixes
        if total >= _MAX_FILES_COUNTED:
            break
    return matching * 2 > total


def _family(stack: Stack) -> str:
    """Name of the base stack: ``python`` for ``python-flask``."""
    return stack.parent or stack.name


def match_stack(
    directory: Path,
    stacks: dict[str, Stack],
    declared: str = "",
) -> Stack | None:
    """Match a directory against available stack detection rules.

    Checks each stack's detection rules against the directory contents:
    - files_any_of: at least one must exist
    - files_all_of: all must exist
    - content_contains: file must contain the specified string
    - content_any_of: at least one file must contain its string, ignoring case
    - fallback_files: used only when no stack matches the rules above
    - mostly_suffixes: used only when no stack matches any other rule

    When several stacks match, the highest priority wins, then the family in
    alphabetical order, then variants before their base stack.

    Files cannot settle everything: a library looks like any other Python
    project, and one directory can hold two languages. ``declared`` (the
    stack from project.yml) decides those cases, as long as its family
    matches the directory.

    Returns the matching stack, or None.
    """
    entries = _entries(directory)
    matches = sorted(
        (
            s for s in stacks.values()
            if s.detection.automatic and _rule_matches(directory, s.detection, entries)
        ),
        key=lambda s: (-s.detection.priority, _family(s), not s.parent),
    )
    if not matches:
        matches = [
            s for s in stacks.values()
            if not entries.isdisjoint(s.detection.fallback_files)
        ]
    if not matches:
        matches = [
            s for s in stacks.values() if _is_mostly(directory, s.detection.mostly_suffixes)
        ]

    wanted = stacks.get(declared)
    if wanted:
        same_family = [s for s in matches if _family(s) == _family(wanted)]
        if same_family:
            # A declared variant is a choice; a declared base can be refined
            return wanted if wanted.parent else same_family[0]

    return matches[0] if matches else None


def detect_version(directory: Path, stack_name: str) -> str | None:
    """Try to detect the version of a module from its config files.

    Checks technology-specific marker files in order of specificity.
    """
    # Python: pyproject.toml
    pyproject = directory / "pyproject.toml"
    if pyproject.is_file():
        try:
            content = pyproject.read_text(encoding="utf-8")
            match = re.search(r'version\s*=\s*"([^"]+)"', content)
            if match:
                return match.group(1)
        except OSError:
            pass

    # Node / TypeScript: package.json
    package_json = directory / "package.json"
    if package_json.is_file():
        try:
            import json

            data = json.loads(package_json.read_text(encoding="utf-8"))
            version = data.get("version")
            return str(version) if version is not None else None
        except (OSError, json.JSONDecodeError):
            pass

    # Go: go.mod  →  module version from the go directive
    go_mod = directory / "go.mod"
    if go_mod.is_file():
        try:
            content = go_mod.read_text(encoding="utf-8")
            match = re.search(r"^go\s+(\d+\.\d+(?:\.\d+)?)", content, re.MULTILINE)
            if match:
                return match.group(1)
        except OSError:
            pass

    # Rust: Cargo.toml
    cargo = directory / "Cargo.toml"
    if cargo.is_file():
        try:
            content = cargo.read_text(encoding="utf-8")
            match = re.search(r'version\s*=\s*"([^"]+)"', content)
            if match:
                return match.group(1)
        except OSError:
            pass

    # Elixir: mix.exs  →  version: "x.y.z"
    mix = directory / "mix.exs"
    if mix.is_file():
        try:
            content = mix.read_text(encoding="utf-8")
            match = re.search(r'version:\s*"([^"]+)"', content)
            if match:
                return match.group(1)
        except OSError:
            pass

    # Helm: Chart.yaml
    chart = directory / "Chart.yaml"
    if chart.is_file():
        try:
            content = chart.read_text(encoding="utf-8")
            match = re.search(r"^version:\s*(.+)$", content, re.MULTILINE)
            if match:
                return match.group(1).strip().strip("\"'")
        except OSError:
            pass

    return None


def _find_file(filename: str, dirs: list[Path]) -> Path | None:
    """Find a file in a list of directories, return first match."""
    for d in dirs:
        candidate = d / filename
        if candidate.is_file():
            return candidate
    return None


def detect_runtime_constraint(
    directory: Path,
    stack_name: str,
    project_root: Path | None = None,
    stacks: dict[str, Stack] | None = None,
) -> tuple[str | None, str | None, str | None]:
    """Extract the runtime version constraint for a module.

    Uses a 3-tier hierarchy (most specific wins):

    Tier 1 — Module's own config file:
        pyproject.toml (requires-python), package.json (engines.node),
        go.mod (go directive), Cargo.toml (rust-version).
        Checked in the module directory ONLY (not project root).
        Source: "module"

    Tier 2 — Stack definition's requires:
        The module's detected stack declares what runtime it needs.
        e.g. python-flask inherits python ≥ 3.8 from parent python.
        Uses the adapter's min_version from the resolved stack.
        Source: "stack"

    Tier 3 — Project root config:
        Root-level pyproject.toml, package.json, go.mod.
        Shared across all modules — weakest signal.
        Source: "project"

    Returns (raw_constraint, floor_version, source):
    - raw_constraint: the constraint string (e.g. ">=3.8")
    - floor_version: parsed lowest version (e.g. "3.8")
    - source: "module" | "stack" | "project" | None
    """

    # ── Tier 1: Module's own config file ─────────────────────
    raw, _source = _extract_constraint_from_dir(directory, stack_name)
    if raw is not None:
        floor = _parse_constraint_floor(raw)
        if floor:
            return raw, floor, "module"

    # ── Tier 2: Stack definition's requires ──────────────────
    if stacks:
        raw_stack, floor_stack = _extract_constraint_from_stack(
            stack_name, stacks,
        )
        if floor_stack:
            return raw_stack, floor_stack, "stack"

    # ── Tier 3: Project root config ──────────────────────────
    if project_root and project_root != directory:
        raw, _source = _extract_constraint_from_dir(project_root, stack_name)
        if raw is not None:
            floor = _parse_constraint_floor(raw)
            if floor:
                return raw, floor, "project"

    return None, None, None


def _extract_constraint_from_dir(
    directory: Path,
    stack_name: str,
) -> tuple[str | None, str | None]:
    """Extract runtime constraint from config files in a single directory.

    Returns (raw_constraint, source_hint) — source_hint is unused,
    the caller determines the source tier.
    """
    # Python: pyproject.toml → requires-python
    if stack_name.startswith("python"):
        pyproject = directory / "pyproject.toml"
        if pyproject.is_file():
            try:
                content = pyproject.read_text(encoding="utf-8")
                match = re.search(r'requires-python\s*=\s*"([^"]+)"', content)
                if match:
                    return match.group(1), None
            except OSError:
                pass

    # Node / TypeScript: package.json → engines.node
    if stack_name.startswith(("node", "typescript")):
        package_json = directory / "package.json"
        if package_json.is_file():
            try:
                import json

                data = json.loads(package_json.read_text(encoding="utf-8"))
                engines = data.get("engines", {})
                node_constraint = engines.get("node")
                if node_constraint:
                    return str(node_constraint), None
            except (OSError, json.JSONDecodeError):
                pass

    # Go: go.mod → go directive
    if stack_name.startswith("go"):
        go_mod = directory / "go.mod"
        if go_mod.is_file():
            try:
                content = go_mod.read_text(encoding="utf-8")
                match = re.search(
                    r"^go\s+(\d+\.\d+(?:\.\d+)?)", content, re.MULTILINE,
                )
                if match:
                    return match.group(1), None
            except OSError:
                pass

    # Rust: Cargo.toml → rust-version
    if stack_name.startswith("rust"):
        cargo = directory / "Cargo.toml"
        if cargo.is_file():
            try:
                content = cargo.read_text(encoding="utf-8")
                match = re.search(r'rust-version\s*=\s*"([^"]+)"', content)
                if match:
                    return match.group(1), None
            except OSError:
                pass

    return None, None


def _extract_constraint_from_stack(
    stack_name: str,
    stacks: dict[str, Stack],
) -> tuple[str | None, str | None]:
    """Extract runtime floor from a stack definition's requires field.

    Maps adapter names to runtime ecosystems:
      python → Python runtime (has min_version)
      node   → Node.js runtime (has min_version)
      shell  → generic (no runtime version — Go, Rust, etc. use config files)

    Returns (constraint_string, floor_version).
    """
    stack = stacks.get(stack_name)
    if not stack:
        return None, None

    # Adapters that represent a language runtime with meaningful version
    _runtime_adapters = {"python", "node"}

    for req in stack.requires:
        if req.adapter in _runtime_adapters and req.min_version:
            constraint = f">={req.min_version}"
            return constraint, req.min_version

    return None, None


def _parse_constraint_floor(constraint: str) -> str | None:
    """Extract the lowest version from a constraint string.

    Handles common formats:
      ">=3.8"        → "3.8"
      ">=3.8,<4"     → "3.8"
      ">=3.8.0"      → "3.8.0"
      "~=3.8"        → "3.8"
      "^18"          → "18"
      ">=18.0.0"     → "18.0.0"
      "18.x"         → "18"
      "1.21"         → "1.21"  (bare version, e.g. go.mod)
    """
    # Try to find >=X.Y or ~=X.Y pattern first
    match = re.search(r"[>~^]=?\s*(\d+(?:\.\d+)*)", constraint)
    if match:
        return match.group(1)

    # Bare version (e.g. go.mod "1.21", rust-version "1.75")
    match = re.match(r"(\d+(?:\.\d+)*)", constraint.strip())
    if match:
        return match.group(1)

    # "18.x" style
    match = re.match(r"(\d+)\.x", constraint.strip())
    if match:
        return match.group(1)

    return None


def detect_language(stack_name: str) -> str | None:
    """Infer primary language from stack name.

    Uses prefix matching so stack variants (e.g. python-flask,
    java-maven) automatically resolve to their base language.
    """
    lang_map = {
        # ── Service stacks (languages) ──────────────────────────
        "python": "python",
        "node": "javascript",
        "typescript": "typescript",
        "go": "go",
        "rust": "rust",
        "ruby": "ruby",
        "java": "java",
        "dotnet": "csharp",
        "swift": "swift",
        "elixir": "elixir",
        "zig": "zig",
        "cpp": "cpp",
        "c": "c",
        "protobuf": "protobuf",
        # ── Ops / infra stacks ──────────────────────────────────
        "terraform": "hcl",
        "helm": "yaml",
        "kubernetes": "yaml",
        "docker-compose": None,
        "static-site": "html",
        # ── Docs ────────────────────────────────────────────────
        "markdown": None,
    }
    # Exact match first
    if stack_name in lang_map:
        return lang_map[stack_name]
    # Longest prefix match for variants (e.g. python-flask → python)
    best_match: str | None = None
    best_len = 0
    for prefix, lang in lang_map.items():
        if stack_name.startswith(prefix + "-") and len(prefix) > best_len:
            best_match = lang
            best_len = len(prefix)
    return best_match


def detect_modules(
    project: Project,
    project_root: Path,
    stacks: dict[str, Stack],
) -> DetectionResult:
    """Detect modules declared in the project configuration.

    For each module reference in project.yml:
    1. Check if the path exists
    2. Try to match it against stack detection rules
    3. Extract version information
    4. Build an enriched Module model

    Args:
        project: The loaded project configuration.
        project_root: Absolute path to the project root.
        stacks: Available stack definitions.

    Returns:
        DetectionResult with enriched modules.
    """
    result = DetectionResult()

    for ref in project.modules:
        module_dir = project_root / ref.path

        if not module_dir.is_dir():
            logger.warning("Module '%s' path does not exist: %s", ref.name, ref.path)
            result.unmatched_refs.append(ref.name)
            # Still add the module, but mark as not detected
            result.modules.append(
                Module(
                    name=ref.name,
                    path=ref.path,
                    domain=ref.domain,
                    stack_name=ref.stack,
                    description=ref.description,
                    detected=False,
                )
            )
            continue

        # Try to match stack
        matched_stack = match_stack(module_dir, stacks, declared=ref.stack)

        # Determine effective stack name
        detected_stack_name = matched_stack.name if matched_stack else ""
        effective_stack = detected_stack_name or ref.stack

        # Detect version
        version = detect_version(module_dir, effective_stack)

        # Detect language
        language = detect_language(effective_stack)

        # Detect runtime constraint (3-tier: module → stack → project)
        runtime_constraint, runtime_floor, floor_source = detect_runtime_constraint(
            module_dir, effective_stack,
            project_root=project_root,
            stacks=stacks,
        )

        module = Module(
            name=ref.name,
            path=ref.path,
            domain=ref.domain,
            stack_name=ref.stack,
            description=ref.description,
            detected=True,
            detected_stack=detected_stack_name,
            version=version,
            language=language,
            runtime_constraint=runtime_constraint,
            runtime_floor=runtime_floor,
            runtime_floor_source=floor_source,
        )
        result.modules.append(module)

        logger.info(
            "Detected module '%s': stack=%s, version=%s",
            ref.name,
            module.effective_stack,
            version,
        )

    return result


def detect_stack_names(project_root: Path) -> list[str]:
    """Stacks used in a project, each once. Empty when the project can't be read."""
    from devops_control_plane.core.config.loader import ConfigError, load_project
    from devops_control_plane.core.config.stack_loader import discover_stacks

    try:
        project = load_project(project_root / "project.yml")
    except ConfigError:
        return []
    modules = detect_modules(project, project_root, discover_stacks()).modules
    return list(dict.fromkeys(m.effective_stack for m in modules if m.effective_stack))


def _is_workspace(root: Path) -> bool:
    """Whether the root builds its members itself (Cargo, npm, pnpm, Go, Gradle, uv)."""
    return (
        _contains(root / "Cargo.toml", "[workspace]")
        or _contains(root / "package.json", '"workspaces"')
        or _contains(root / "pyproject.toml", "[tool.uv.workspace]")
        or any(
            (root / f).is_file()
            for f in ("pnpm-workspace.yaml", "go.work", "settings.gradle", "settings.gradle.kts")
        )
    )


def _subfolders(directory: Path) -> list[Path]:
    """Folders that may be modules, in alphabetical order."""
    try:
        return sorted(
            d for d in directory.iterdir()
            if d.is_dir()
            and not d.is_symlink()
            and not d.name.startswith(".")
            and d.name.lower() not in _NOT_MODULES
            and not (d / "pyvenv.cfg").is_file()
        )
    except OSError:
        return []


def discover_modules(
    project_root: Path,
    stacks: dict[str, Stack],
    declared: list[ModuleRef] | None = None,
) -> list[Module]:
    """Find the modules of a project that project.yml doesn't list yet.

    Looks at the root, at its folders, and inside folders that only group
    others (``services/api``). Members of a workspace are left out when they
    share the root's stack: the root already builds them.
    """
    known = {os.path.normpath(ref.path) for ref in declared or []}
    names = {ref.name for ref in declared or []}

    root_stack = match_stack(project_root, stacks)
    built_by_root = (
        _family(root_stack) if root_stack and _is_workspace(project_root) else None
    )

    found: list[tuple[Path, Stack]] = []
    if root_stack:
        found.append((project_root, root_stack))

    def look_at(folder: Path) -> bool:
        """Keep the folder if it's a module. Returns whether it has a stack."""
        stack = match_stack(folder, stacks)
        if stack is None:
            return False
        # Any folder may hold notes: only the usual names are documentation
        if (
            stack.detection.mostly_suffixes
            and not _rule_matches(folder, stack.detection, _entries(folder))
            and folder.name.lower() not in _DOC_DIRS
        ):
            return False
        # A package of the root's code comes with it, it isn't a project
        if _family(stack) != built_by_root and not (folder / "__init__.py").is_file():
            found.append((folder, stack))
        return True

    for folder in _subfolders(project_root):
        if look_at(folder):
            continue
        before = len(found)
        for inner in _subfolders(folder):
            look_at(inner)
        # Many pages side by side are one site
        pages = [f for f in found[before:] if f[1].name == "static-site"]
        if len(pages) > 1:
            found[before:] = [f for f in found[before:] if f not in pages]
            found.append((folder, pages[0][1]))

    refs: list[ModuleRef] = []
    for folder, stack in found:
        path = folder.relative_to(project_root).as_posix()
        if path in known:
            continue
        name = project_root.name if path == "." else folder.name
        if name in names:
            name = path.replace("/", "-") if path != "." else f"{name}-root"
        names.add(name)
        refs.append(ModuleRef(name=name, path=path, domain=stack.domain, stack=stack.name))

    return detect_modules(
        Project(name=project_root.name, modules=refs), project_root, stacks,
    ).modules
