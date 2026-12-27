"""
Data models for the changelog & versioning system.

Structured representations of:
    - Conventional Commit messages (parsed)
    - Individual changelog entries
    - Grouped changelog sections (per-version)
    - The full CHANGELOG.md document
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

_BREAKING_RE = re.compile(r"⚠️|\*\*breaking\b|\bBREAKING CHANGE\b", re.IGNORECASE)

# ═══════════════════════════════════════════════════════════════════
#  Conventional Commit message (parsed)
# ═══════════════════════════════════════════════════════════════════


@dataclass
class CCMessage:
    """A parsed Conventional Commit message.

    Handles the full spec::

        <type>[optional scope][optional !]: <description>

        [optional body]

        [optional footer(s)]
        BREAKING CHANGE: <note>

    Attributes:
        type: The commit type (feat, fix, docs, …).
        scope: Optional scope in parentheses (e.g. "k8s", "ui").
        description: The short description after the colon.
        body: Optional multi-line body (paragraph after blank line).
        breaking: Whether this is a breaking change (``!`` or footer).
        breaking_note: The breaking change description (from ``!`` note
            or ``BREAKING CHANGE:`` footer).  Empty string if not breaking.
        footers: All parsed footers as a dict (key → value).
        raw: The original unparsed message string.
    """

    type: str
    scope: str
    description: str
    body: str = ""
    breaking: bool = False
    breaking_note: str = ""
    footers: dict[str, str] = field(default_factory=dict)
    raw: str = ""

    @property
    def header(self) -> str:
        """Reconstruct the CC header line.

        Examples::

            feat(k8s)!: add multi-cluster support
            fix: correct mobile overflow
        """
        h = self.type
        if self.scope:
            h += f"({self.scope})"
        if self.breaking:
            h += "!"
        h += f": {self.description}"
        return h

    @property
    def full_message(self) -> str:
        """Reconstruct the full commit message (header + body + footers).

        Suitable for passing to ``git commit -m``.
        """
        parts = [self.header]

        if self.body:
            parts.append("")  # blank line separator
            parts.append(self.body)

        # Reconstruct footers
        footer_lines: list[str] = []
        for key, value in self.footers.items():
            # BREAKING CHANGE is already indicated by the ! — but we
            # include the footer if there's an explicit note
            footer_lines.append(f"{key}: {value}")

        if footer_lines:
            parts.append("")  # blank line separator
            parts.extend(footer_lines)

        return "\n".join(parts)


# ═══════════════════════════════════════════════════════════════════
#  Changelog entries, groups and sections
#
#  Each knows its lines in the file: ``line`` is the first one, and
#  ``end`` the one after the last, blank lines at the end left out.
# ═══════════════════════════════════════════════════════════════════


@dataclass
class ChangelogEntry:
    """An item of a list. ``text`` has no bullet, and wrapped lines are joined."""

    text: str
    line: int
    end: int

    @property
    def breaking(self) -> bool:
        return bool(_BREAKING_RE.search(self.text))


@dataclass
class ChangelogGroup:
    """What is under a ``###`` heading. ``label`` is the heading, "" without one."""

    label: str
    key: str
    line: int
    end: int
    entries: list[ChangelogEntry] = field(default_factory=list)


@dataclass
class ChangelogSection:
    """A version. That of what isn't released yet is ``Unreleased``."""

    version: str
    line: int
    end: int
    date: str = ""
    groups: list[ChangelogGroup] = field(default_factory=list)

    @property
    def is_unreleased(self) -> bool:
        return self.version.lower() == "unreleased"

    @property
    def entries(self) -> list[ChangelogEntry]:
        return [entry for group in self.groups for entry in group.entries]

    @property
    def has_breaking(self) -> bool:
        return any(entry.breaking for entry in self.entries)


@dataclass
class Changelog:
    """What CHANGELOG.md says, and its lines."""

    lines: list[str]
    sections: list[ChangelogSection] = field(default_factory=list)

    @property
    def unreleased(self) -> ChangelogSection | None:
        return next((s for s in self.sections if s.is_unreleased), None)

    @property
    def releases(self) -> list[ChangelogSection]:
        return [s for s in self.sections if not s.is_unreleased]

    @property
    def latest_version(self) -> str | None:
        """The first release of the file, or None."""
        return self.releases[0].version if self.releases else None

    def section(self, version: str) -> ChangelogSection | None:
        name = version.lower().removeprefix("v")
        return next((s for s in self.sections if s.version.lower() == name), None)

    def body(self, section: ChangelogSection) -> str:
        """What is written under the heading of a version."""
        return "\n".join(self.lines[section.line + 1:section.end]).strip("\n")
