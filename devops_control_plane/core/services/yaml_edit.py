"""
Save data to a YAML file that people also write by hand.

``yaml.dump`` would erase their comments and their layout. Here, the new data is
compared with the file, and only the values that differ are written again. The
result is read back: if it doesn't say exactly the new data, the whole file is
written with ``yaml.dump``, so that a save never writes anything else.
"""

from __future__ import annotations

import re
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any

import yaml

from devops_control_plane.core.services.text_file import read_text, replace_text

Edit = tuple[int, int, str]  # start, end, new text


class _CantEditError(Exception):
    """A part that can only be written again as a whole."""


class _Dumper(yaml.SafeDumper):
    """Lists are indented under their key, and a value never refers to another."""

    def increase_indent(self, flow: bool = False, indentless: bool = False) -> None:
        super().increase_indent(flow, False)

    def ignore_aliases(self, data: Any) -> bool:
        return True


def _dump(data: Any, *, flow: bool = False, style: str | None = None) -> str:
    text: str = yaml.dump(
        data, Dumper=_Dumper, sort_keys=False, allow_unicode=True, width=10_000,
        default_flow_style=flow, default_style=style,
    )
    return text.removesuffix("\n").removesuffix("\n...")


def _indent(text: str, column: int) -> str:
    """Indent the lines after the first one."""
    first, *rest = text.split("\n")
    return "\n".join([first, *(" " * column + line if line else line for line in rest)])


def content_end(text: str, node: yaml.Node) -> int:
    """Where the last line of a value ends, without the blank lines and comments after it."""
    last = node
    while isinstance(last, yaml.CollectionNode) and not last.flow_style and last.value:
        last = last.value[-1][1] if isinstance(last, yaml.MappingNode) else last.value[-1]
    end = len(text[:last.end_mark.index].rstrip())
    line_end = text.find("\n", end)
    return len(text) if line_end == -1 else line_end


def _same(one: Any, other: Any) -> bool:
    """Whether two values are written the same. For Python, 1 == 1.0 == True."""
    if type(one) is not type(other):
        return False
    if isinstance(one, dict):
        return one.keys() == other.keys() and all(_same(one[key], other[key]) for key in one)
    if isinstance(one, list):
        return len(one) == len(other) and all(map(_same, one, other))
    return bool(one == other)


def _line_start(text: str, index: int) -> int:
    return text.rfind("\n", 0, index) + 1


def _is_block(node: yaml.Node, kind: type[yaml.CollectionNode]) -> bool:
    return isinstance(node, kind) and not node.flow_style and bool(node.value)


def _edit_mapping(
    text: str, node: yaml.MappingNode, old: dict[Any, Any], new: dict[Any, Any],
) -> list[Edit]:
    if len(node.value) != len(old) or any(key.tag.endswith(":merge") for key, _ in node.value):
        raise _CantEditError  # keys written twice, or taken from elsewhere with "<<"
    edits: list[Edit] = []
    last_kept = None
    for (key_node, value_node), (key, value) in zip(node.value, old.items(), strict=True):
        if key in new:
            last_kept = key_node, value_node
            if not _same(value, new[key]):
                edits += _edit_value(text, key_node, value_node, key, value, new[key])
            continue
        start = _line_start(text, key_node.start_mark.index)
        if text[start:key_node.start_mark.index].strip():
            raise _CantEditError  # the first key of an item, beside its dash
        edits.append((start, _after(text, key_node, value_node) + 1, ""))
    if last_kept is None:
        raise _CantEditError
    added = {key: value for key, value in new.items() if key not in old}
    if added:
        column = node.start_mark.column
        end = _after(text, *last_kept)
        lines = " " * column + _indent(_dump(added), column)
        edits.append((end, end, f"\n{lines}"))
    return edits


def _after(text: str, key_node: yaml.Node, value_node: yaml.Node) -> int:
    """The end of the line where a key and its value end."""
    if value_node.start_mark.index < key_node.end_mark.index:  # *alias: the value is elsewhere
        end = text.find("\n", key_node.end_mark.index)
        return len(text) if end == -1 else end
    return content_end(text, value_node)


def _edit_value(
    text: str, key_node: yaml.Node, node: yaml.Node, key: Any, old: Any, new: Any,
) -> list[Edit]:
    """Change the value of a key."""
    alias = node.start_mark.index < key_node.end_mark.index
    if not alias:
        try:
            return _edit_inside(text, node, old, new)
        except _CantEditError:
            pass
    colon = text.index(":", key_node.end_mark.index) + 1
    end = _after(text, key_node, node)
    written = _dump({key: new})
    value = written[written.index(":", len(_dump(key))) + 1:]
    line_end = text.find("\n", colon)
    if value.startswith("\n") and not alias and line_end < node.start_mark.index:
        colon = line_end  # "key:  # comment", then the value: the comment stays
    return [(colon, end, _indent(value, key_node.start_mark.column))]


def _edit_inside(text: str, node: yaml.Node, old: Any, new: Any) -> list[Edit]:
    """Change a value where it is."""
    if isinstance(old, dict) and isinstance(new, dict) and new and _is_block(node, yaml.MappingNode):
        assert isinstance(node, yaml.MappingNode)
        return _edit_mapping(text, node, old, new)
    if isinstance(old, list) and isinstance(new, list) and new and _is_block(node, yaml.SequenceNode):
        assert isinstance(node, yaml.SequenceNode)
        return _edit_sequence(text, node, old, new)
    start, end = node.start_mark.index, node.end_mark.index
    if start == end or "\n" in text[start:end]:
        raise _CantEditError  # nothing after the colon, or a value of several lines
    if isinstance(node, yaml.ScalarNode):
        if isinstance(new, (dict, list)):
            if new:
                raise _CantEditError
            return [(start, end, _dump(new, flow=True))]
        value = _dump(new, style=node.style if isinstance(new, str) else None)
    elif isinstance(new, (dict, list)):
        value = _dump(new, flow=True)
    else:
        value = _dump(new)
    if "\n" in value or value.startswith(("|", ">")):
        raise _CantEditError
    return [(start, end, value)]


def _name(item: Any) -> str:
    """What says that an item is the same as before, once changed."""
    if isinstance(item, dict):
        for key in ("name", "id", "path"):
            if key in item:
                return f"{key}: {item[key]}"
    return repr(item)


def _edit_sequence(text: str, node: yaml.SequenceNode, old: list[Any], new: list[Any]) -> list[Edit]:
    if any(item.start_mark.index < node.start_mark.index for item in node.value):
        raise _CantEditError  # *alias
    edits: list[Edit] = []
    column = node.start_mark.column
    matcher = SequenceMatcher(None, [_name(i) for i in old], [_name(i) for i in new], autojunk=False)
    for kind, i1, i2, j1, j2 in matcher.get_opcodes():
        pairs = min(i2 - i1, j2 - j1) if kind in ("equal", "replace") else 0
        for i, j in zip(range(i1, i1 + pairs), range(j1, j1 + pairs), strict=True):
            if not _same(old[i], new[j]):
                edits += _edit_item(text, node.value[i], old[i], new[j])
        for i in range(i1 + pairs, i2):
            dash = text.rindex("-", 0, node.value[i].start_mark.index)
            start = _line_start(text, dash)
            if text[start:dash].strip():
                raise _CantEditError  # a list in a list, on the same line
            edits.append((start, content_end(text, node.value[i]) + 1, ""))
        if j1 + pairs < j2:
            lines = _indent(_dump(new[j1 + pairs:j2]), column)
            last = i1 + pairs - 1
            if last >= 0:
                end = content_end(text, node.value[last])
                edits.append((end, end, f"\n{' ' * column}{lines}"))
            else:
                start = node.start_mark.index
                edits.append((start, start, f"{lines}\n{' ' * column}"))
    return edits


def _edit_item(text: str, node: yaml.Node, old: Any, new: Any) -> list[Edit]:
    try:
        return _edit_inside(text, node, old, new)
    except _CantEditError:
        start = node.start_mark.index
        if start == node.end_mark.index:
            raise
        end = content_end(text, node)
        return [(start, end, _indent(_dump(new), node.start_mark.column))]


def edit_yaml(text: str, data: dict[str, Any]) -> str | None:
    """The text of a YAML file, changed to say ``data``. None if that can't be done."""
    old = yaml.safe_load(text)
    node = yaml.compose(text, Loader=yaml.SafeLoader)
    if not isinstance(old, dict) or not isinstance(node, yaml.MappingNode) or not old or node.flow_style:
        return None
    if _same(old, data):
        return text
    source = text if text.endswith("\n") else text + "\n"
    try:
        edits = _edit_mapping(source, node, old, data)
        result = source
        # From the end, so that positions stay right. Of two additions at the same place, the
        # inner one was found first, and has to come first in the file
        limit = len(source) + 1
        for start, end, new in reversed(sorted(edits, key=lambda e: (e[0], e[1]))):
            if end > limit:
                return None
            result, limit = result[:start] + new + result[end:], start
        return result if _same(yaml.safe_load(result), data) else None
    except (_CantEditError, ValueError, yaml.YAMLError):
        return None


def save_yaml(path: Path, data: dict[str, Any], *, header: str = "") -> None:
    """Save data to a YAML file, keeping the comments and the layout that it has.

    Args:
        path: The file, created if needed.
        data: All that the file must say.
        header: Comment at the top of a new file.
    """
    before = read_text(path) if path.is_file() else ""
    text = before.replace("\r\n", "\n")
    after = edit_yaml(text, data) if text.strip() else None
    if after is None:
        if text.strip():
            # At least the comments at the top
            comments = re.match(r"(?:[ \t]*(?:#.*)?\n)*", text)
            header = comments.group() if comments else ""
        after = header + yaml.dump(data, default_flow_style=False, allow_unicode=True, sort_keys=False)
    if "\r\n" in before:
        after = after.replace("\n", "\r\n")
    if after != before:
        replace_text(path, after)
