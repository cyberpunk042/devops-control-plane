"""Init-file analyzer — detect logic leaks in module index files.

This module provides:
- Universal data models for module-index file analysis
- An InitAnalyzer protocol for pluggable language support
- A PythonInitAnalyzer for __init__.py files

Design principle: OBSERVE, DON'T JUDGE.
"This __init__.py has 22 functions" is a fact.
Whether that's acceptable is a human decision.

Multi-language ready: the InitAnalyzer protocol works for any language.
Python has __init__.py, JavaScript has index.js/index.ts,
Go has package-level files, etc.  Each gets its own analyzer.
"""

from __future__ import annotations

import ast
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol, runtime_checkable

from devops_control_plane.core.config import source_layout

# ═══════════════════════════════════════════════════════════════════
#  Universal Data Models
# ═══════════════════════════════════════════════════════════════════


@dataclass
class InitFunctionInfo:
    """A function defined in a module-index file."""

    name: str
    lineno: int
    end_lineno: int
    body_lines: int
    has_docstring: bool = False
    is_trivial: bool = False    # Single return/pass/raise = trivial

    # ── Classification (populated by analyzer) ──
    decorators: list[str] = field(default_factory=list)
    is_route_handler: bool = False      # Has @bp.route / @app.route
    is_cli_command: bool = False        # Has @click.command / @click.group
    is_registration: bool = False       # Registry pattern (get_X, register_X)


@dataclass
class InitClassInfo:
    """A class defined in a module-index file."""

    name: str
    lineno: int
    end_lineno: int
    body_lines: int
    method_count: int = 0


@dataclass
class InitFileAnalysis:
    """Facts about a single module-index file.

    Every field is an observation — no field implies judgment.
    "22 functions in __init__.py" is a fact.
    """

    # ── Identity ──
    file_path: str                     # Relative path
    language: str                      # "python" | "javascript" | etc.

    # ── Size metrics ──
    total_lines: int = 0
    code_lines: int = 0                # Excluding blank + pure comments

    # ── Observations ──
    functions: list[InitFunctionInfo] = field(default_factory=list)
    classes: list[InitClassInfo] = field(default_factory=list)
    import_count: int = 0              # Number of import statements
    has_all_export: bool = False       # Has __all__ / module.exports definition
    has_complex_logic: bool = False    # Loops, non-trivial conditionals

    # ── Structural insight ──
    has_blueprint_def: bool = False    # Contains Blueprint() or click.group()
    re_export_count: int = 0           # "from .module import X" style re-exports
    has_type_checking: bool = False    # Has TYPE_CHECKING guard block

    @property
    def function_count(self) -> int:
        return len(self.functions)

    @property
    def class_count(self) -> int:
        return len(self.classes)

    @property
    def total_function_lines(self) -> int:
        return sum(f.body_lines for f in self.functions)

    @property
    def total_class_lines(self) -> int:
        return sum(c.body_lines for c in self.classes)

    @property
    def logic_lines(self) -> int:
        """Lines of non-import, non-docstring code defined in functions/classes."""
        return self.total_function_lines + self.total_class_lines

    @property
    def is_clean(self) -> bool:
        """True if this init has no functions or classes (only imports/exports)."""
        return self.function_count == 0 and self.class_count == 0

    @property
    def route_handler_count(self) -> int:
        """Number of route handler functions."""
        return sum(1 for f in self.functions if f.is_route_handler)

    @property
    def cli_command_count(self) -> int:
        """Number of CLI command functions."""
        return sum(1 for f in self.functions if f.is_cli_command)

    @property
    def registration_count(self) -> int:
        """Number of registration helper functions."""
        return sum(1 for f in self.functions if f.is_registration)

    @property
    def other_function_count(self) -> int:
        """Functions that aren't route handlers, CLI commands, or registrations."""
        return sum(
            1 for f in self.functions
            if not f.is_route_handler
            and not f.is_cli_command
            and not f.is_registration
        )


@dataclass
class InitAuditResult:
    """Complete module-index audit result — facts only."""

    language: str
    files: list[InitFileAnalysis] = field(default_factory=list)

    @property
    def total_files(self) -> int:
        return len(self.files)

    @property
    def clean_files(self) -> int:
        return sum(1 for f in self.files if f.is_clean)

    @property
    def files_with_logic(self) -> int:
        return sum(1 for f in self.files if not f.is_clean)

    @property
    def total_leaked_functions(self) -> int:
        return sum(f.function_count for f in self.files)

    @property
    def total_leaked_classes(self) -> int:
        return sum(f.class_count for f in self.files)


# ═══════════════════════════════════════════════════════════════════
#  Protocol
# ═══════════════════════════════════════════════════════════════════


@runtime_checkable
class InitAnalyzer(Protocol):
    """Protocol for language-specific module-index analyzers."""

    @property
    def language(self) -> str:
        """Language name."""
        ...

    @property
    def index_filename(self) -> str:
        """The index filename for this language (e.g., '__init__.py')."""
        ...

    def analyze(self, root: Path, scope: str | None = None) -> InitAuditResult:
        """Analyze all module-index files under root.

        Args:
            root: Project root directory.
            scope: Optional scope to limit search (e.g., "core/services").

        Returns:
            InitAuditResult with all analyzed files.
        """
        ...


# ═══════════════════════════════════════════════════════════════════
#  Python __init__.py Analyzer
# ═══════════════════════════════════════════════════════════════════


class PythonInitAnalyzer:
    """Analyze Python __init__.py files for logic leaks.

    What is considered "clean" for __init__.py:
    - Module docstring
    - Import statements (including re-exports: from .x import Y)
    - __all__ assignment
    - Simple constants (ALL_CAPS = literal)
    - TYPE_CHECKING blocks
    - Blueprint / click.group definitions (framework patterns)

    What is observed as "logic":
    - Function definitions (except trivial one-liners)
    - Class definitions
    - Loops, complex conditionals
    """

    @property
    def language(self) -> str:
        return "python"

    @property
    def index_filename(self) -> str:
        return "__init__.py"

    def analyze(
        self,
        root: Path,
        scope: str | None = None,
        *,
        source_dir: str | None = None,
    ) -> InitAuditResult:
        """Analyze all __init__.py files under root/source_dir.

        Args:
            root: Project root.
            scope: Optional directory scope (e.g., "core/services").
            source_dir: Source directory relative to root (default: detect it).

        Returns:
            InitAuditResult with all analyzed init files.
        """
        search_dir = root / (source_dir or source_layout.source_dir(root))
        if scope:
            search_dir = search_dir / scope.replace(".", "/")

        if not search_dir.is_dir():
            return InitAuditResult(language="python")

        files: list[InitFileAnalysis] = []

        for init_file in sorted(search_dir.rglob("__init__.py")):
            if "__pycache__" in str(init_file):
                continue

            analysis = self._analyze_file(init_file, root)
            if analysis is not None:
                files.append(analysis)

        return InitAuditResult(language="python", files=files)

    def _analyze_file(
        self,
        filepath: Path,
        project_root: Path,
    ) -> InitFileAnalysis | None:
        """Analyze a single __init__.py file."""
        try:
            source = filepath.read_text()
            tree = ast.parse(source, filename=str(filepath))
        except (OSError, SyntaxError):
            return None

        rel_path = str(filepath.relative_to(project_root))
        lines = source.splitlines()
        total_lines = len(lines)
        code_lines = sum(
            1 for line in lines
            if line.strip() and not line.strip().startswith("#")
        )

        analysis = InitFileAnalysis(
            file_path=rel_path,
            language="python",
            total_lines=total_lines,
            code_lines=code_lines,
        )

        for node in ast.iter_child_nodes(tree):
            if isinstance(node, ast.FunctionDef):
                analysis.functions.append(self._analyze_function(node))
            elif isinstance(node, ast.ClassDef):
                analysis.classes.append(self._analyze_class(node))
            elif isinstance(node, (ast.Import, ast.ImportFrom)):
                analysis.import_count += 1
                # Count re-exports: "from .module import X"
                if (
                    isinstance(node, ast.ImportFrom)
                    and node.level > 0  # relative import
                ):
                    analysis.re_export_count += 1
            elif isinstance(node, ast.Assign):
                # Check for __all__
                for target in node.targets:
                    if isinstance(target, ast.Name) and target.id == "__all__":
                        analysis.has_all_export = True
                # Check for Blueprint() / click.group() assignments
                if isinstance(node.value, ast.Call):
                    call_name = _get_call_name(node.value)
                    if call_name in {"Blueprint", "click.group", "Group"}:
                        analysis.has_blueprint_def = True
            elif isinstance(node, (ast.For, ast.While)):
                analysis.has_complex_logic = True
            elif isinstance(node, ast.If):
                # TYPE_CHECKING is fine
                if isinstance(node.test, ast.Name) and node.test.id == "TYPE_CHECKING":
                    analysis.has_type_checking = True
                    continue
                # Simple import guards (try: import x except ImportError) are fine
                analysis.has_complex_logic = True

        return analysis

    @staticmethod
    def _analyze_function(node: ast.FunctionDef) -> InitFunctionInfo:
        """Extract facts about a function defined in __init__.py."""
        body_lines = (node.end_lineno or node.lineno) - node.lineno

        # Check docstring
        has_docstring = bool(
            node.body
            and isinstance(node.body[0], ast.Expr)
            and isinstance(node.body[0].value, ast.Constant)
            and isinstance(node.body[0].value.value, str)
        )

        # Check if trivial (single statement: return, pass, raise, or ...)
        real_body = node.body
        if has_docstring:
            real_body = node.body[1:]

        is_trivial = bool(
            len(real_body) <= 1
            and real_body
            and isinstance(real_body[0], (ast.Return, ast.Pass, ast.Raise, ast.Expr))
        )

        # ── Extract decorator names for classification ──
        decorators: list[str] = []
        is_route = False
        is_cli = False
        for deco in node.decorator_list:
            deco_name = _get_decorator_name(deco)
            if deco_name:
                decorators.append(deco_name)
                # Route handler detection
                if deco_name in {
                    "route", "get", "post", "put", "delete", "patch",
                }:
                    is_route = True
                # CLI command detection
                if deco_name in {"command", "group", "pass_context"}:
                    is_cli = True

        # Registration pattern: function named get_X, register_X, list_Xs
        is_reg = (
            not is_route
            and not is_cli
            and (
                node.name.startswith("get_")
                or node.name.startswith("register_")
                or node.name.startswith("list_")
                or node.name.startswith("_register_")
            )
        )

        return InitFunctionInfo(
            name=node.name,
            lineno=node.lineno,
            end_lineno=node.end_lineno or node.lineno,
            body_lines=body_lines,
            has_docstring=has_docstring,
            is_trivial=is_trivial,
            decorators=decorators,
            is_route_handler=is_route,
            is_cli_command=is_cli,
            is_registration=is_reg,
        )

    @staticmethod
    def _analyze_class(node: ast.ClassDef) -> InitClassInfo:
        """Extract facts about a class defined in __init__.py."""
        body_lines = (node.end_lineno or node.lineno) - node.lineno

        method_count = sum(
            1 for n in ast.iter_child_nodes(node)
            if isinstance(n, ast.FunctionDef)
        )

        return InitClassInfo(
            name=node.name,
            lineno=node.lineno,
            end_lineno=node.end_lineno or node.lineno,
            body_lines=body_lines,
            method_count=method_count,
        )


# ═══════════════════════════════════════════════════════════════════
#  AST Helpers
# ═══════════════════════════════════════════════════════════════════


def _get_decorator_name(node: ast.expr) -> str | None:
    """Extract the leaf name from a decorator node.

    Handles: @route, @bp.route, @app.route("/path"), @click.command()
    Returns the rightmost name: 'route', 'command', etc.
    """
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    if isinstance(node, ast.Call):
        return _get_decorator_name(node.func)
    return None


def _get_call_name(node: ast.Call) -> str | None:
    """Extract the function name from a Call node.

    Handles: Blueprint(...), click.group(...), etc.
    Returns the leaf name or 'module.name' for attribute calls.
    """
    func = node.func
    if isinstance(func, ast.Name):
        return func.id
    if isinstance(func, ast.Attribute):
        if isinstance(func.value, ast.Name):
            return f"{func.value.id}.{func.attr}"
        return func.attr
    return None
