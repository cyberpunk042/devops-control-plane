"""
The .env format — the one place that reads and writes its lines.

A line can end with a comment, and ``# local-only`` there means that the key
must not be sent to GitHub. Changing a value must keep both.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path

from devops_control_plane.core.services.git.ignore import ensure_ignored

LOCAL_ONLY = "# local-only"

# ``vault create`` used to write a comment after this key, and it was read as part
# of it. Files were encrypted with the result, so it must still be read that way.
ENC_KEY = "CONTENT_VAULT_ENC_KEY"

_QUOTED = re.compile(r"""\s*(["'])(.*?)\1(?:\s+(#.*))?\s*""")


@dataclass(frozen=True)
class EnvLine:
    """A ``KEY=value  # comment`` line."""

    key: str
    value: str
    comment: str = ""
    exported: bool = False

    @property
    def local_only(self) -> bool:
        return LOCAL_ONLY in self.comment


def parse_line(line: str) -> EnvLine | None:
    """Read a line. None when it doesn't set a key."""
    text = line.strip()
    if not text or text.startswith("#") or "=" not in text:
        return None
    exported = text.startswith("export ")
    key, _, raw = text.removeprefix("export ").partition("=")
    key = key.strip()

    if key == ENC_KEY:
        value, comment = raw.strip(), ""
        if value.endswith(LOCAL_ONLY):
            value, comment = value.removesuffix(LOCAL_ONLY).rstrip(), LOCAL_ONLY
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
    elif quoted := _QUOTED.fullmatch(raw):
        value, comment = quoted[2], quoted[3] or ""
    else:
        value, *rest = re.split(r"\s+(?=#)", raw, maxsplit=1)
        value, comment = value.strip(), rest[0] if rest else ""
    return EnvLine(key, value, comment, exported)


def format_line(key: str, value: str, old: EnvLine | None = None) -> str:
    """Write a line, with the comment of the one it replaces."""
    if re.search(r"[\s#=\"']", value):
        quote = "'" if '"' in value and "'" not in value else '"'
        value = f"{quote}{value}{quote}"
    prefix = "export " if old and old.exported else ""
    comment = f"  {old.comment}" if old and old.comment else ""
    return f"{prefix}{key}={value}{comment}"


def parse(content: str) -> dict[str, str]:
    """The values of a .env file, from its text."""
    lines = filter(None, map(parse_line, content.splitlines()))
    return {line.key: line.value for line in lines}


def read(path: Path) -> dict[str, str]:
    """The values of a .env file (empty if it doesn't exist)."""
    return parse(path.read_text(encoding="utf-8")) if path.is_file() else {}


def local_only_keys(path: Path) -> set[str]:
    """Keys that must stay on this computer."""
    if not path.is_file():
        return set()
    lines = filter(None, map(parse_line, path.read_text(encoding="utf-8").splitlines()))
    return {line.key for line in lines if line.local_only}


def write_lines(path: Path, lines: Iterable[str]) -> None:
    """Write a .env file, and make sure that git ignores it."""
    ensure_ignored(path)
    path.write_text("\n".join(lines).rstrip("\n") + "\n", encoding="utf-8")


def change(path: Path, values: Mapping[str, str], delete: Iterable[str] = ()) -> list[str]:
    """Set and delete keys. The rest of the file stays as it is.

    Returns:
        The keys that were deleted.
    """
    content = path.read_text(encoding="utf-8") if path.is_file() else ""
    to_add, to_delete = dict(values), set(delete)
    lines: list[str] = []
    deleted: list[str] = []
    for text in content.splitlines():
        line = parse_line(text)
        if line and line.key in to_delete:
            deleted.append(line.key)
            continue
        if line and line.key in values:
            text = format_line(line.key, values[line.key], line)
            to_add.pop(line.key, None)
        lines.append(text)
    lines.extend(format_line(key, value) for key, value in to_add.items())
    write_lines(path, lines)
    return deleted
