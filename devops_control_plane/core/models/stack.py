"""
Stack model — technology knowledge.

Stacks define how a kind of module behaves: what it needs, how to
detect it, and what automations are available. Stacks are reusable
across modules and projects.
"""

from __future__ import annotations

from pydantic import BaseModel, Field


class DetectionRule(BaseModel):
    """How to detect this stack in a directory.

    Detection checks for the presence of specific files and optionally
    searches file contents for identifying strings.
    """

    files_any_of: list[str] = Field(default_factory=list)
    files_all_of: list[str] = Field(default_factory=list)
    content_contains: dict[str, str] = Field(default_factory=dict)
    # e.g. {"pyproject.toml": "fastapi"} — file must contain string

    content_any_of: dict[str, str] = Field(default_factory=dict)
    # e.g. {"pyproject.toml": "flask", "requirements.txt": "flask"} — at least
    # one file must contain its string. Ignores case, as package names do.

    fallback_files: list[str] = Field(default_factory=list)
    # Files too generic to decide (a Makefile): used only when no stack matches

    mostly_suffixes: list[str] = Field(default_factory=list)
    # e.g. [".md"] — used only when nothing else matches: most of the
    # directory's files end this way

    priority: int = 0
    # When several stacks match, the highest wins. Not inherited by variants.

    automatic: bool = True
    # False for variants with no rule of their own (python-lib): files cannot
    # tell them from their parent, so only project.yml can select them.
    # Set by the loader.


class AdapterRequirement(BaseModel):
    """A required tool adapter with optional version constraint."""

    adapter: str          # adapter name (e.g., "python", "docker")
    min_version: str = "" # minimum version (e.g., "3.11")


class StackCapability(BaseModel):
    """A named capability that this stack supports.

    Maps automation names to adapter commands, allowing the engine
    to know what a stack can do without hardcoding behavior.
    """

    name: str             # capability name (e.g., "install", "lint", "test")
    adapter: str = ""     # which adapter handles this
    command: str = ""     # default command pattern
    description: str = ""
    interactive: bool = False  # keeps running or reads the keyboard: needs a terminal


class Stack(BaseModel):
    """Technology knowledge — how a kind of module behaves.

    Stacks are loaded from stacks/<name>/stack.yml and matched to
    modules during detection.  Flavored stacks (e.g. ``python-flask``)
    declare a ``parent`` and inherit detection rules, requirements, and
    capabilities from the parent stack.  The loader resolves this at
    load time — consumers always see flat, fully-resolved stacks.
    """

    name: str
    description: str = ""
    detail: str = ""            # Rich description for assistant panel. Inherited from parent if empty.
    domain: str = "service"
    icon: str = ""              # Emoji for UI (e.g. 🐍). Inherited from parent if empty.
    parent: str = ""            # Parent stack name (empty = base stack, no inheritance)

    # What this stack needs
    requires: list[AdapterRequirement] = Field(default_factory=list)

    # How to detect it
    detection: DetectionRule = Field(default_factory=DetectionRule)

    # What it can do
    capabilities: list[StackCapability] = Field(default_factory=list)

    def has_capability(self, name: str) -> bool:
        """Check if this stack supports a named capability."""
        return any(c.name == name for c in self.capabilities)

    def get_capability(self, name: str) -> StackCapability | None:
        """Look up a capability by name."""
        for cap in self.capabilities:
            if cap.name == name:
                return cap
        return None

    @property
    def capability_names(self) -> list[str]:
        """List all supported capability names."""
        return [c.name for c in self.capabilities]
