"""
Changelog engine — read and change CHANGELOG.md.

People write this file by hand, so only the lines concerned change: the rest,
its headings and its layout stay as they are. Three styles of headings are known,
and what is added follows that of the file:

    ### Added            Keep a Changelog (https://keepachangelog.com)
    ### Features         tools that write it from Conventional Commits
    ### ✨ Features      files started by the control plane

The result is read again before it's written, to be sure that it says what it
should. All functions are channel-independent (no Flask, no HTTP).
"""

from __future__ import annotations

import copy
import logging
import re
import subprocess
import textwrap
from datetime import UTC, datetime
from pathlib import Path

from devops_control_plane.core.services.changelog.models import (
    CCMessage,
    Changelog,
    ChangelogEntry,
    ChangelogGroup,
    ChangelogSection,
)
from devops_control_plane.core.services.changelog.parser import (
    SECTION_ORDER,
    cc_bump_type,
    cc_section,
    normalize_type,
    parse_cc_message,
)
from devops_control_plane.core.services.text_file import read_text, replace_text

logger = logging.getLogger(__name__)

CHANGELOG_FILE = "CHANGELOG.md"

_HEADER = """\
# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).
"""

# The headings of Keep a Changelog, in its order
_KEEP_TITLES = {
    "feat": "Added",
    "changed": "Changed",
    "deprecated": "Deprecated",
    "removed": "Removed",
    "fix": "Fixed",
    "security": "Security",
}

_KEYS = {title.lower(): key for key, title in _KEEP_TITLES.items()}
_KEYS.update({cc_section(key)[1].lower(): key for key in SECTION_ORDER})

# ## [Unreleased]    ## [1.2.0] - 2026-03-03    ## [1.2.0](https://…) (2026-03-03)    ## v1.2.0
_VERSION_RE = re.compile(
    r"^#{2,3}\s+(?:\[(?P<linked>[^\]]+)\]|(?P<plain>\S+))(?P<rest>.*)$",
)
_DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2}")
_GROUP_RE = re.compile(r"^###\s+(?P<label>.*?)\s*#*$")
_ENTRY_RE = re.compile(r"^(?P<bullet> {0,3}[-*+]\s+)(?P<text>\S.*)$")
_LINK_RE = re.compile(r"^\[[^\]]+\]:\s")
_FENCE_RE = re.compile(r"^\s*(```|~~~)")
# A line that isn't the rest of a sentence: a list in the entry, code, a quote, a table
_BLOCK_RE = re.compile(r"^\s*([-*+]\s|\d+[.)]\s|```|~~~|>|\||#)")
_UNRELEASED_LINK_RE = re.compile(
    r"^\[unreleased\]:\s*(?P<base>\S+/compare/)(?P<last>\S+?)\.\.\.(?P<head>\S+)\s*$", re.IGNORECASE,
)


class ChangelogError(Exception):
    """A change that can't be made. The file wasn't touched."""


# ═══════════════════════════════════════════════════════════════════
#  Read
# ═══════════════════════════════════════════════════════════════════


def load_changelog(project_root: Path) -> Changelog | None:
    """What CHANGELOG.md says, or None if there is no such file."""
    text = _read(project_root)
    return None if text is None else parse_changelog(text)


def _read(project_root: Path) -> str | None:
    path = project_root / CHANGELOG_FILE
    if not path.is_file():
        return None
    try:
        return read_text(path).replace("\r\n", "\n")
    except (OSError, UnicodeDecodeError) as e:
        raise ChangelogError(f"Can't read {CHANGELOG_FILE}: {e}") from e


def _version_of(line: str) -> tuple[str, str] | None:
    """The version and the date of a heading, if it's that of a version."""
    match = _VERSION_RE.match(line)
    if not match:
        return None
    name = (match["linked"] or match["plain"]).strip()
    version = re.sub(r"^v(?=\d)", "", name)
    if version.lower() != "unreleased" and (
        not re.match(r"\d+(\.\d+)*", version) or _DATE_RE.match(version)
    ):
        return None
    date = _DATE_RE.search(match["rest"])
    return version, date.group() if date else ""


def _key_of(label: str) -> str:
    """The type of the entries under a heading: "Added", "Features", "✨ Features"."""
    title = re.sub(r"^\W+", "", label).lower()
    return _KEYS.get(title, "other")


def parse_changelog(text: str) -> Changelog:
    """Read the versions, their groups and their entries."""
    lines = text.split("\n")
    changelog = Changelog(lines=lines)
    section: ChangelogSection | None = None
    group: ChangelogGroup | None = None
    entry: ChangelogEntry | None = None
    margin = 0  # where the text of the entry starts
    fenced = after_blank = False

    for number, line in enumerate(lines):
        blank, was_blank = not line.strip(), after_blank
        after_blank = blank
        if blank:
            continue
        indent = len(line) - len(line.lstrip())
        inside = entry is not None and (indent >= min(margin, 2) if was_blank or fenced else True)

        if _FENCE_RE.match(line):
            fenced = not fenced
        elif not fenced:
            if version := _version_of(line):
                section = ChangelogSection(version[0], number, number + 1, version[1])
                changelog.sections.append(section)
                group = entry = None
                continue
            if re.match(r"^#{1,2}\s", line) or _LINK_RE.match(line):
                section = group = entry = None  # another chapter, or the links at the end
                continue
            if section is None:
                continue
            if match := _GROUP_RE.match(line):
                group = ChangelogGroup(match["label"], _key_of(match["label"]), number, number + 1)
                section.groups.append(group)
                section.end = number + 1
                entry = None
                continue
            match = _ENTRY_RE.match(line)
            if match and (entry is None or indent < max(margin, 2)):
                if group is None:
                    group = ChangelogGroup("", "other", number, number)
                    section.groups.append(group)
                margin = len(match["bullet"])
                entry = ChangelogEntry(match["text"], number, number + 1)
                group.entries.append(entry)
                group.end = section.end = number + 1
                continue
        if section is None:
            continue
        if inside and entry is not None:
            entry.end = number + 1
        else:
            entry = None
        section.end = number + 1
        if group is not None:
            group.end = number + 1

    for section in changelog.sections:
        for entry in section.entries:
            entry.text = _entry_text(lines[entry.line:entry.end])
    return changelog


def _entry_text(lines: list[str]) -> str:
    match = _ENTRY_RE.match(lines[0])
    assert match is not None
    margin = len(match["bullet"])
    rest = [line[min(margin, len(line) - len(line.lstrip())):].rstrip() for line in lines[1:]]
    first = match["text"].rstrip()
    if any(not line or _BLOCK_RE.match(line) for line in rest):
        return "\n".join([first, *rest])
    return " ".join([first, *(line.strip() for line in rest)])


def section_as_dict(section: ChangelogSection) -> dict:
    """A version, ready for JSON."""
    return {
        "version": section.version,
        "date": section.date,
        "groups": [
            {
                "label": group.label,
                "key": group.key,
                "items": [{"text": e.text, "breaking": e.breaking} for e in group.entries],
            }
            for group in section.groups if group.entries
        ],
        "entry_count": len(section.entries),
        "has_breaking": section.has_breaking,
    }


def suggested_bump(section: ChangelogSection | None) -> str:
    """How the version should change, from what is in a section."""
    return cc_bump_type([
        CCMessage(type=group.key, scope="", description=entry.text, breaking=entry.breaking)
        for group in (section.groups if section else []) for entry in group.entries
    ])


# ═══════════════════════════════════════════════════════════════════
#  Write
# ═══════════════════════════════════════════════════════════════════


def _outline(changelog: Changelog) -> list[tuple[str, str, list[tuple[str, list[str]]]]]:
    """What a changelog says, whatever its layout."""
    return [
        (s.version, s.date, [(g.label, [e.text for e in g.entries]) for g in s.groups])
        for s in changelog.sections
    ]


def _save(project_root: Path, lines: list[str], expected: Changelog) -> None:
    """Write the file, if it says exactly what is expected."""
    text = "\n".join(lines).rstrip("\n") + "\n"
    if _outline(parse_changelog(text)) != _outline(expected):
        raise ChangelogError(
            f"{CHANGELOG_FILE} is written in a way that can't be changed safely. "
            "Nothing was changed: edit it by hand"
        )
    path = project_root / CHANGELOG_FILE
    if path.is_file() and "\r\n" in read_text(path):
        text = text.replace("\n", "\r\n")
    replace_text(path, text)


def _style(changelog: Changelog) -> str:
    """How the file writes its headings: "keep", "plain" or "emoji"."""
    for section in sorted(changelog.sections, key=lambda s: not s.is_unreleased):
        for group in section.groups:
            if group.label in _KEEP_TITLES.values():
                return "keep"
            if group.key != "other":
                return "plain" if group.label[0].isalpha() else "emoji"
    return "emoji"


def _heading(changelog: Changelog, key: str) -> tuple[str, list[str]]:
    """The heading of a type in this file, and all headings in their order."""
    style = _style(changelog)
    if style == "keep":
        return _KEEP_TITLES.get(key, "Changed"), list(_KEEP_TITLES.values())

    def label(name: str) -> str:
        emoji, title = cc_section(name)
        return title if style == "plain" else f"{emoji} {title}"

    return label(key), [label(name) for name in SECTION_ORDER]


def headings(changelog: Changelog | None) -> dict[str, str]:
    """The heading of each type of entry in this file."""
    changelog = changelog or Changelog(lines=[])
    return {key: _heading(changelog, key)[0] for key in SECTION_ORDER}


def _wrap_width(changelog: Changelog) -> int:
    """The width at which the file wraps its entries. 0 = it doesn't."""
    return max((
        len(line)
        for section in changelog.sections for entry in section.entries
        if entry.end - entry.line > 1 and "\n" not in entry.text
        for line in changelog.lines[entry.line:entry.end]
    ), default=0)


def _entry_lines(changelog: Changelog, text: str, bullet: str) -> list[str]:
    margin = " " * len(bullet)
    width = _wrap_width(changelog)
    if width and "\n" not in text:
        wrapped = textwrap.wrap(
            text, max(width, 40), initial_indent=bullet, subsequent_indent=margin,
            break_long_words=False, break_on_hyphens=False,
        )
        # A word that starts a line must not become a list or a title
        if not any(_BLOCK_RE.match(line) for line in wrapped[1:]):
            return wrapped
    first, *rest = text.split("\n")
    return [f"{bullet}{first}", *(f"{margin}{line}".rstrip() for line in rest)]


def _clean_text(text: str) -> str:
    """One paragraph becomes one line. Lists and code in an entry keep theirs."""
    lines = [line.rstrip() for line in text.strip().split("\n")]
    if any(not line or _BLOCK_RE.match(line) for line in lines[1:]):
        return "\n".join(lines)
    return " ".join(text.split())


def format_entry_text(
    description: str,
    *,
    scope: str = "",
    breaking: bool = False,
) -> str:
    """Write an entry, without its bullet.

    Examples::

        >>> format_entry_text("add multi-cluster", scope="k8s", breaking=True)
        '**k8s:** add multi-cluster ⚠️ **BREAKING**'
        >>> format_entry_text("fix overflow")
        'fix overflow'
    """
    text = description
    if scope:
        text = f"**{scope}:** {text}"
    if breaking:
        text += " ⚠️ **BREAKING**"
    return text


def _insert_block(lines: list[str], at: int, block: list[str]) -> None:
    """Insert lines with a blank line before and after."""
    before = [""] if at and lines[at - 1].strip() else []
    after = [""] if at < len(lines) and lines[at].strip() else []
    lines[at:at] = [*before, *block, *after]


def _with_unreleased(changelog: Changelog) -> Changelog:
    """The changelog, with an [Unreleased] section if it had none."""
    if changelog.unreleased:
        return changelog
    lines = list(changelog.lines)
    if changelog.sections:
        at = changelog.sections[0].line
    else:
        # Before the first chapter or the links, or else at the end
        at = next((
            i for i, line in enumerate(lines) if re.match(r"^##\s", line) or _LINK_RE.match(line)
        ), len("\n".join(lines).rstrip().split("\n")))
    _insert_block(lines, at, ["## [Unreleased]"])
    return parse_changelog("\n".join(lines))


def add_entry(
    project_root: Path, entry_type: str, text: str, *, breaking: bool = False,
) -> dict:
    """Add an entry to what isn't released yet. Creates the file if needed.

    Args:
        project_root: Project root directory.
        entry_type: A commit type such as "feat" or "fix", or "changed",
            "deprecated", "removed" or "security".
        text: The entry.
        breaking: Mark it as a breaking change.

    Returns:
        {"added": bool, "text": str, "heading": str}. An entry that is
        already there isn't added twice.
    """
    text = _clean_text(text)
    if not text:
        raise ChangelogError("The entry is empty")
    content = _read(project_root)
    changelog = _with_unreleased(parse_changelog(content if content and content.strip() else _HEADER))
    section = changelog.unreleased
    assert section is not None
    if breaking and not ChangelogEntry(text, 0, 0).breaking:
        text = format_entry_text(text, breaking=True)

    key = normalize_type(entry_type)
    label, order = _heading(changelog, key)
    group = next((g for g in section.groups if g.label == label), None) or next(
        (g for g in section.groups if g.key == key != "other"), None,
    )
    if any(entry.text == text for entry in section.entries):
        return {"added": False, "text": text, "heading": group.label if group else label}

    lines = list(changelog.lines)
    expected = copy.deepcopy(changelog)
    new_section = expected.unreleased
    assert new_section is not None
    new = ChangelogEntry(text, 0, 0)

    if group:
        last = group.entries[-1] if group.entries else None
        bullet = _bullet(changelog, last)
        new_lines = _entry_lines(changelog, text, bullet)
        if last:
            lines[last.end:last.end] = new_lines
        elif _blank_after_headings(changelog):
            _insert_block(lines, group.end, new_lines)
        else:
            lines[group.end:group.end] = new_lines
        new_section.groups[section.groups.index(group)].entries.append(new)
    else:
        block = [f"### {label}"]
        if _blank_after_headings(changelog):
            block.append("")
        block += _entry_lines(changelog, text, _bullet(changelog, None))
        # Before the first group that comes after it in the usual order
        rank = order.index(label) if label in order else len(order)
        index = next((
            i for i, g in enumerate(section.groups)
            if g.label in order and order.index(g.label) > rank
        ), len(section.groups))
        at = section.groups[index].line if index < len(section.groups) else section.end
        _insert_block(lines, at, block)
        new_section.groups.insert(index, ChangelogGroup(label, key, 0, 0, [new]))

    _save(project_root, lines, expected)
    return {"added": True, "text": text, "heading": group.label if group else label}


def _bullet(changelog: Changelog, near: ChangelogEntry | None) -> str:
    """The bullet of an entry, or that of the file."""
    entry = near or next((e for s in changelog.sections for e in s.entries), None)
    match = _ENTRY_RE.match(changelog.lines[entry.line]) if entry else None
    return match["bullet"] if match else "- "


def _blank_after_headings(changelog: Changelog) -> bool:
    return any(
        not changelog.lines[group.line + 1].strip()
        for section in changelog.sections for group in section.groups
        if group.label and group.entries
    )


def add_commit(project_root: Path, message: str, *, custom_text: str = "") -> dict:
    """Add a Conventional Commit to what isn't released yet.

    Args:
        project_root: Project root directory.
        message: The full commit message.
        custom_text: What to write in place of the description of the commit.
    """
    commit = parse_cc_message(message)
    text = custom_text or format_entry_text(commit.description, scope=commit.scope)
    entry_type = commit.type if commit.type != "other" else "chore"
    return add_entry(project_root, entry_type, text, breaking=commit.breaking)


def _find_entry(project_root: Path, text: str) -> tuple[Changelog, int, int]:
    """An entry that isn't released yet, by its text: the place of its group, and its own."""
    changelog = load_changelog(project_root)
    section = changelog.unreleased if changelog else None
    if changelog and section:
        for i, group in enumerate(section.groups):
            for j, entry in enumerate(group.entries):
                if entry.text == text.strip():
                    return changelog, i, j
    raise ChangelogError("There is no such entry in [Unreleased]")


def edit_entry(project_root: Path, old_text: str, new_text: str) -> None:
    """Replace the text of an entry that isn't released yet."""
    changelog, i, j = _find_entry(project_root, old_text)
    new_text = _clean_text(new_text)
    if not new_text:
        raise ChangelogError("The entry is empty")
    expected = copy.deepcopy(changelog)
    assert changelog.unreleased is not None and expected.unreleased is not None
    entry = changelog.unreleased.groups[i].entries[j]
    lines = list(changelog.lines)
    lines[entry.line:entry.end] = _entry_lines(changelog, new_text, _bullet(changelog, entry))
    expected.unreleased.groups[i].entries[j].text = new_text
    _save(project_root, lines, expected)


def remove_entry(project_root: Path, text: str) -> None:
    """Remove an entry that isn't released yet, and its heading if it was the only one."""
    changelog, i, j = _find_entry(project_root, text)
    expected = copy.deepcopy(changelog)
    assert changelog.unreleased is not None and expected.unreleased is not None
    group = changelog.unreleased.groups[i]
    entry = group.entries[j]
    # Text that isn't an entry can also be under the heading: it stays, and so does the heading
    start, end = entry.line, entry.end
    if len(group.entries) == 1 and not any(
        line.strip() for line in changelog.lines[group.line + 1:start] + changelog.lines[end:group.end]
    ):
        start, end = min(group.line, start), group.end
        while start and end < len(changelog.lines) and not (
            changelog.lines[start - 1].strip() or changelog.lines[end].strip()
        ):
            end += 1  # not two blank lines in a row
        del expected.unreleased.groups[i]
    else:
        del expected.unreleased.groups[i].entries[j]
        if not group.label and not expected.unreleased.groups[i].entries:
            del expected.unreleased.groups[i]
    _save(project_root, changelog.lines[:start] + changelog.lines[end:], expected)


# ═══════════════════════════════════════════════════════════════════
#  Release
# ═══════════════════════════════════════════════════════════════════


def release_text(changelog: Changelog, version: str, *, date: str = "") -> str:
    """The changelog, once what isn't released yet becomes a version.

    The new heading is written as that of the last release, and the links that
    compare versions, at the end of the file, are brought up to date.
    """
    section = changelog.unreleased
    if section is None or not section.entries:
        raise ChangelogError(f"Nothing to release: [Unreleased] is empty in {CHANGELOG_FILE}")
    if changelog.section(version):
        raise ChangelogError(f"{CHANGELOG_FILE} already has the version {version}")
    date = date or datetime.now(UTC).strftime("%Y-%m-%d")

    heading = f"## [{version}] - {date}"
    if changelog.releases:
        last = changelog.releases[0]
        line = changelog.lines[last.line].rstrip()
        if last.date and "](" not in line and "YANKED" not in line.upper() and line.startswith("## "):
            heading = line.replace(last.version, version, 1).replace(last.date, date, 1)

    lines = list(changelog.lines)
    for i, line in enumerate(lines):
        if link := _UNRELEASED_LINK_RE.match(line):
            tag = f"v{version}" if link["last"].startswith("v") else version
            lines[i:i + 1] = [
                f"{line[:line.index(']') + 1]}: {link['base']}{tag}...{link['head']}",
                f"[{version}]: {link['base']}{link['last']}...{tag}",
            ]
            break
    lines[section.line + 1:section.line + 1] = ["", heading]

    text = "\n".join(lines).rstrip("\n") + "\n"
    expected = copy.deepcopy(changelog)
    index = changelog.sections.index(section)
    released = expected.sections[index]
    released.version, released.date = version, date
    expected.sections.insert(index, ChangelogSection("Unreleased", 0, 0))
    before = [(v if v.lower() != "unreleased" else "Unreleased", d, g) for v, d, g in _outline(expected)]
    after = [
        (v if v.lower() != "unreleased" else "Unreleased", d, g)
        for v, d, g in _outline(parse_changelog(text))
    ]
    if before != after:
        raise ChangelogError(
            f"{CHANGELOG_FILE} is written in a way that can't be changed safely: edit it by hand"
        )
    return text


# ═══════════════════════════════════════════════════════════════════
#  From the git history
# ═══════════════════════════════════════════════════════════════════


def changelog_from_git(project_root: Path, *, max_commits: int = 200) -> tuple[str, int]:
    """Write a first changelog from the commits, one section for each version tag.

    Returns:
        The text, and the number of commits in it.
    """
    try:
        result = subprocess.run(
            ["git", "log", f"--max-count={max_commits}", "--no-merges",
             "--decorate=short", "--decorate-refs=refs/tags/*", "--pretty=format:%cs%x1f%D%x1f%s"],
            cwd=str(project_root), capture_output=True, text=True, timeout=15,
        )
    except (subprocess.TimeoutExpired, FileNotFoundError) as e:
        raise ChangelogError(f"Can't read the git history: {e}") from e
    if result.returncode != 0:
        raise ChangelogError(f"Can't read the git history: {result.stderr.strip()}")

    versions: list[tuple[str, dict[str, list[str]]]] = [("## [Unreleased]", {})]
    count = 0
    for line in result.stdout.splitlines():
        date, refs, subject = line.split("\x1f", 2)
        tags = [ref.removeprefix("tag: ") for ref in refs.split(", ") if ref]
        version = next((t for t in tags if re.match(r"v?\d+(\.\d+)+", t)), None)
        if version:
            versions.append((f"## [{version.removeprefix('v')}] - {date}", {}))
        if not subject.strip():
            continue
        commit = parse_cc_message(subject)
        key = commit.type if commit.type != "other" else "chore"
        text = format_entry_text(commit.description, scope=commit.scope, breaking=commit.breaking)
        entries = versions[-1][1].setdefault(key, [])
        count += 1
        if text not in entries:
            entries.append(text)

    lines = [_HEADER]
    for heading, groups in versions:
        lines += [heading, ""]
        for key in sorted(groups, key=lambda k: SECTION_ORDER.index(k) if k in SECTION_ORDER else 99):
            emoji, title = cc_section(key)
            lines += [f"### {emoji} {title}", *(f"- {text}" for text in groups[key]), ""]
    return "\n".join(lines).rstrip("\n") + "\n", count


def create_changelog(project_root: Path, text: str) -> None:
    """Write a first changelog. An existing one is never replaced."""
    path = project_root / CHANGELOG_FILE
    if path.exists():
        raise ChangelogError(f"There is already a {CHANGELOG_FILE}. It was left as it is")
    replace_text(path, text)
