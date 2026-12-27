"""
Add and remove modules, environments and artifact targets in project.yml.

People edit this file, so only the lines concerned change: comments, order and
layout stay. PyYAML gives the position of each value, and the result is read
again before it's written, to be sure that it says what it should.
"""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any

import yaml

from devops_control_plane.core.config.loader import ConfigError, load_project
from devops_control_plane.core.config.stack_loader import discover_stacks
from devops_control_plane.core.engine.executor import _resolve_stack
from devops_control_plane.core.models.project import Project
from devops_control_plane.core.services.audit_helpers import make_auditor
from devops_control_plane.core.services.detection import match_stack
from devops_control_plane.core.services.vault.env_ops import read_active_env

_audit = make_auditor("config")

# .env.<name> already has another use
_RESERVED_ENVS = {"active", "vault", "example", "sample", "template", "backup", "local"}


# ── Text of the file ────────────────────────────────────────────────


def _node(text: str, key: str) -> yaml.Node | None:
    """The value of a key. ``a.b`` is the key b of the section a."""
    node: yaml.Node | None = yaml.compose(text, Loader=yaml.SafeLoader)
    for part in key.split("."):
        if not isinstance(node, yaml.MappingNode):
            return None
        node = next((value for name, value in node.value if name.value == part), None)
    return node


def _find(text: str, key: str) -> yaml.SequenceNode | None:
    """The list under a key."""
    node = _node(text, key)
    return node if isinstance(node, yaml.SequenceNode) else None


def _content_end(text: str, node: yaml.Node) -> int:
    """Where the last line of a value ends, without the blank lines and comments after it."""
    last = node
    while isinstance(last, yaml.CollectionNode) and not last.flow_style and last.value:
        last = last.value[-1][1] if isinstance(last, yaml.MappingNode) else last.value[-1]
    end = len(text[:last.end_mark.index].rstrip())
    line_end = text.find("\n", end)
    return len(text) if line_end == -1 else line_end


def _dump_item(item: dict[str, Any], indent: int) -> str:
    body = yaml.dump([item], sort_keys=False, allow_unicode=True, width=10_000).rstrip("\n")
    return "\n".join(" " * indent + line for line in body.split("\n"))


def _flow(item: dict[str, Any]) -> str:
    return yaml.dump(
        item, sort_keys=False, allow_unicode=True, width=10_000, default_flow_style=True,
    ).strip()


def _add_item(text: str, key: str, item: dict[str, Any]) -> str:
    items = _find(text, key)
    if items is None:
        section, _, name = key.rpartition(".")
        parent = _node(text, section) if section else None
        if isinstance(parent, yaml.MappingNode) and parent.value and not parent.flow_style:
            end, indent = _content_end(text, parent), parent.start_mark.column
            new = f"{' ' * indent}{name}:\n{_dump_item(item, indent + 2)}"
            return f"{text[:end]}\n{new}{text[end:]}"
        head = f"{section}:\n  {name}:" if section else f"{name}:"
        return f"{text.rstrip()}\n\n{head}\n{_dump_item(item, 4 if section else 2)}\n"
    if not items.value:  # "modules: []"
        start = text.rindex(":", 0, items.start_mark.index) + 1
        indent = 2 * len(key.split("."))
        return f"{text[:start]}\n{_dump_item(item, indent)}{text[items.end_mark.index:]}"
    if items.flow_style:
        end = items.value[-1].end_mark.index
        return f"{text[:end]}, {_flow(item)}{text[end:]}"
    end = _content_end(text, items)
    return f"{text[:end]}\n{_dump_item(item, items.start_mark.column)}{text[end:]}"


def _remove_item(text: str, key: str, index: int) -> str:
    items = _find(text, key)
    assert items is not None
    if len(items.value) == 1:
        if items.flow_style:
            start, end = items.start_mark.index, items.end_mark.index
            return f"{text[:start]}[]{text[end:]}"
        start = text.rindex(":", 0, items.start_mark.index) + 1
        return f"{text[:start]} []{text[_content_end(text, items):]}"
    node = items.value[index]
    if items.flow_style:
        if index:
            start, end = items.value[index - 1].end_mark.index, node.end_mark.index
        else:
            start, end = node.start_mark.index, items.value[1].start_mark.index
        return text[:start] + text[end:]
    dash = text.rindex("-", 0, node.start_mark.index)
    start = text.rfind("\n", 0, dash) + 1
    return text[:start] + text[_content_end(text, node) + 1:]


def _set_value(text: str, key: str, index: int, name: str, value: str) -> str:
    """Replace a word in an item of a list."""
    items = _find(text, key)
    assert items is not None
    for field, node in items.value[index].value:
        if field.value == name:
            return text[:node.start_mark.index] + value + text[node.end_mark.index:]
    return text


# ── Changes ─────────────────────────────────────────────────────────


def _read(config_path: Path) -> tuple[str, dict[str, Any], Project]:
    project = load_project(config_path)  # says what is wrong with the file
    with config_path.open(encoding="utf-8", newline="") as file:
        text = file.read()
    return text, yaml.safe_load(text), project


def _write(config_path: Path, before: str, after: str, expected: dict[str, Any]) -> None:
    """Write the file, if it says exactly what is expected."""
    try:
        same = yaml.safe_load(after) == expected
    except yaml.YAMLError:
        same = False
    if not same:
        raise ConfigError(
            f"{config_path.name} is written in a way that can't be changed safely. "
            "Nothing was changed: edit it by hand"
        )
    if "\r\n" in before:
        after = after.replace("\r\n", "\n").replace("\n", "\r\n")
    # The new file takes the place of the old one in one step, and keeps its permissions
    target = config_path.resolve()
    temporary = target.with_name(f".{target.name}.{os.getpid()}.tmp")
    try:
        with temporary.open("w", encoding="utf-8", newline="") as file:
            file.write(after)
        temporary.chmod(target.stat().st_mode & 0o777)
        temporary.replace(target)
    finally:
        temporary.unlink(missing_ok=True)


def _items(data: dict[str, Any], key: str) -> list[dict[str, Any]]:
    """The list under a key of the file's data, created if it isn't there.

    Lists are copied: with an anchor, YAML gives the same one to several keys.
    """
    *sections, name = key.split(".")
    for section in sections:
        data[section] = dict(data.get(section) or {})
        data = data[section]
    data[name] = list(data.get(name) or [])
    items: list[dict[str, Any]] = data[name]
    return items


def _add(config_path: Path, key: str, item: dict[str, Any]) -> None:
    before, data, _ = _read(config_path)
    after = before
    # Only one environment can be the default one
    items = _items(data, key)
    if item.get("default"):
        for index, other in enumerate(items):
            if other.get("default"):
                after = _set_value(after, key, index, "default", "false")
                other["default"] = False
    after = _add_item(after, key, item)
    items.append(item)
    _write(config_path, before, after, data)


def _remove(config_path: Path, key: str, name: str) -> dict[str, Any]:
    before, data, _ = _read(config_path)
    items = _items(data, key)
    index = next(i for i, item in enumerate(items) if str(item["name"]) == name)
    removed = items.pop(index)
    _write(config_path, before, _remove_item(before, key, index), data)
    return removed


def _clean(item: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in item.items() if value}


def add_artifact_target(config_path: Path, target: dict[str, Any]) -> None:
    """Add an artifact target. Raises ConfigError if the file can't be changed."""
    _add(config_path, "artifacts.targets", _clean(target))


def remove_artifact_target(config_path: Path, name: str) -> None:
    """Remove an artifact target. Raises ConfigError if the file can't be changed."""
    _remove(config_path, "artifacts.targets", name)


def add_module(
    config_path: Path,
    folder: Path,
    *,
    name: str = "",
    stack: str = "",
    domain: str = "",
    description: str = "",
) -> dict:
    """List a folder as a module. Its stack is detected unless given.

    Returns:
        {"ok": True, "module": {...}} or {"error": "..."}.
    """
    root = config_path.parent.resolve()
    folder = folder.resolve()
    if not folder.is_dir():
        return {"error": f"Not a folder: {folder}"}
    if not folder.is_relative_to(root):
        return {"error": f"{folder} is outside the project ({root})"}
    path = folder.relative_to(root).as_posix()

    try:
        _, _, project = _read(config_path)
        for module in project.modules:
            if os.path.normpath(module.path) == os.path.normpath(path):
                return {"error": f"{path} is already the module '{module.name}'"}
        name = name.strip() or folder.name
        if project.get_module(name):
            return {"error": f"There is already a module '{name}'. Choose another name with --name"}

        stacks = discover_stacks()
        found = _resolve_stack(stack, stacks) if stack else match_stack(folder, stacks)
        if stack and found is None:
            return {"error": f"Unknown stack '{stack}'. The stacks are: {', '.join(sorted(stacks))}"}
        item = _clean({
            "name": name,
            "path": path,
            "domain": domain or (found.domain if found else ""),
            "stack": stack or (found.name if found else ""),
            "description": description,
        })
        _add(config_path, "modules", item)
    except (ConfigError, OSError) as e:
        return {"error": str(e)}

    _audit("⚙️ Module Added", f"{name} → {path}", action="added", target=name, detail=item)
    return {"ok": True, "module": item}


def remove_module(config_path: Path, name: str) -> dict:
    """Take a module out of project.yml. Its folder isn't touched."""
    try:
        _, _, project = _read(config_path)
        if project.get_module(name) is None:
            names = ", ".join(m.name for m in project.modules) or "none"
            return {"error": f"No module '{name}'. In project.yml: {names}"}
        item = _remove(config_path, "modules", name)
    except (ConfigError, OSError) as e:
        return {"error": str(e)}

    _audit("⚙️ Module Removed", name, action="removed", target=name, detail=item)
    return {"ok": True, "module": item}


def add_environment(
    config_path: Path, name: str, *, description: str = "", default: bool = False,
) -> dict:
    """Add an environment.

    Returns:
        {"ok": True, "environment": {...}} or {"error": "..."}.
    """
    # It becomes a part of file names: .env.<name>
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]*", name):
        return {"error": f"Invalid name '{name}': use letters, digits, - and _"}
    if name.lower() in _RESERVED_ENVS:
        return {"error": f"'{name}' can't be an environment: .env.{name} has another use"}
    try:
        _, _, project = _read(config_path)
        if project.get_environment(name):
            return {"error": f"There is already an environment '{name}'"}
        item = _clean({"name": name, "description": description, "default": default})
        _add(config_path, "environments", item)
    except (ConfigError, OSError) as e:
        return {"error": str(e)}

    _audit("⚙️ Environment Added", name, action="added", target=name, detail=item)
    return {"ok": True, "environment": item}


def remove_environment(config_path: Path, name: str) -> dict:
    """Take an environment out of project.yml. Its .env files stay.

    Returns:
        {"ok": True, "environment": {...}, "kept_files": [...]} or {"error": "..."}.
    """
    root = config_path.parent.resolve()
    try:
        _, _, project = _read(config_path)
        if project.get_environment(name) is None:
            names = ", ".join(e.name for e in project.environments) or "none"
            return {"error": f"No environment '{name}'. In project.yml: {names}"}
        if len(project.environments) > 1 and read_active_env(root) == name:
            return {"error": f"'{name}' is active. Activate another one first: "
                             "controlplane vault activate <name>"}
        item = _remove(config_path, "environments", name)
    except (ConfigError, OSError) as e:
        return {"error": str(e)}

    kept = [f for f in (f".env.{name}", f".env.{name}.vault") if (root / f).exists()]
    _audit("⚙️ Environment Removed", name, action="removed", target=name, detail=item)
    return {"ok": True, "environment": item, "kept_files": kept}
