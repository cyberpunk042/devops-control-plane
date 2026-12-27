"""
CLI commands for artifacts: the files a project builds to distribute.

Thin wrappers over ``devops_control_plane.core.services.artifacts``.
"""

from __future__ import annotations

import json
import sys
from collections.abc import Generator
from pathlib import Path
from typing import NoReturn

import click

# Written here, as reading them from the builders would slow down every command
BUILDERS = (
    "makefile", "pip", "script", "docker", "npm", "cargo", "go", "maven", "gradle", "dotnet",
    "mix", "gem",
)
KINDS = ("local", "package", "bundle", "script", "container")

_json_option = click.option(
    "--json-output", "--json", "as_json", is_flag=True, help="Output as JSON.",
)


def _resolve_project_root(ctx: click.Context) -> Path:
    from devops_control_plane.core.config.loader import find_project_file

    config_path: Path | None = ctx.obj.get("config_path") or find_project_file()
    return config_path.parent.resolve() if config_path else Path.cwd()


def _fail(message: str, as_json: bool = False) -> NoReturn:
    if as_json:
        click.echo(json.dumps({"error": message}, indent=2))
    else:
        click.secho(f"❌ {message}", fg="red")
    sys.exit(1)


def _size(size: float) -> str:
    return f"{size / 1024 / 1024:.1f} MB" if size > 1024 * 1024 else f"{size / 1024:.1f} KB"


def _follow(events: Generator[str, None, None], as_json: bool) -> dict:
    """Show the progress of a build or a publication. Returns its last event."""
    last: dict = {"ok": False, "error": "Stopped without a result"}
    for line in events:
        event = json.loads(line)
        kind = event["type"]
        if kind == "pipeline_done":
            last = event
        if as_json:
            continue
        if kind == "stage_start":
            click.secho(f"   ▸ {event['label']}", bold=True)
        elif kind == "log":
            click.echo(f"     {event['line']}")
        elif kind == "stage_error":
            click.secho(f"   ✗ {event['error']}", fg="red")
    return last


@click.group()
def artifacts() -> None:
    """Artifacts — build packages, images and bundles, and publish them."""


@artifacts.command("list")
@_json_option
@click.pass_context
def list_targets(ctx: click.Context, as_json: bool) -> None:
    """List the targets of project.yml, with their last build."""
    from dataclasses import asdict

    from devops_control_plane.core.services.artifacts.engine import get_build_status, get_targets

    root = _resolve_project_root(ctx)
    targets = [{**asdict(t), "build": get_build_status(root, t.name)} for t in get_targets(root)]
    if as_json:
        click.echo(json.dumps({"targets": targets}, indent=2))
        return
    if not targets:
        click.secho("No artifact targets in project.yml", fg="yellow")
        click.echo("   See what this project can build: controlplane artifacts detect")
        return

    click.secho(f"📦 Artifact targets ({len(targets)}):", fg="cyan", bold=True)
    for target in targets:
        build = target["build"]
        state = "not built" if not build else (
            f"built {build['built_at']}" if build["ok"] else f"failed {build['built_at']}"
        )
        click.echo(f"   {target['name']}  [{target['builder']}]  {state}")
        if target["description"]:
            click.echo(f"      {target['description']}")


@artifacts.command()
@_json_option
@click.pass_context
def detect(ctx: click.Context, as_json: bool) -> None:
    """Find what this project can build."""
    from devops_control_plane.core.services.artifacts.discovery import detect_artifact_targets
    from devops_control_plane.core.services.artifacts.engine import get_targets

    root = _resolve_project_root(ctx)
    existing = {t.name for t in get_targets(root)}
    found = detect_artifact_targets(root)
    for candidate in found:
        candidate["already_configured"] = candidate["name"] in existing
    if as_json:
        click.echo(json.dumps({"candidates": found}, indent=2))
        return
    if not found:
        click.secho("Nothing found to build", fg="yellow")
        return

    click.secho(f"🔍 This project can build ({len(found)}):", fg="cyan", bold=True)
    for candidate in found:
        mark = "✓" if candidate["already_configured"] else " "
        click.echo(f"  {mark} {candidate['name']}  [{candidate['builder']}]  "
                   f"{candidate.get('description', '')}")
    if new := [c["name"] for c in found if not c["already_configured"]]:
        click.echo(f"\n   To use one: controlplane artifacts add {new[0]}")


@artifacts.command()
@click.argument("name")
@click.option("--builder", type=click.Choice(BUILDERS), default=None,
              help="How it's built. Not needed for a name given by 'artifacts detect'.")
@click.option("--command", "build_cmd", default="", help="Command that builds it.")
@click.option("--target", "build_target", default="", help="Makefile target, or path of a script.")
@click.option("--output", "output_dir", default="", help="Folder it lands in (default: dist/).")
@click.option("--kind", type=click.Choice(KINDS), default=None, help="What it is.")
@click.option("--description", default="", help="Description.")
@_json_option
@click.pass_context
def add(
    ctx: click.Context, name: str, builder: str | None, build_cmd: str, build_target: str,
    output_dir: str, kind: str | None, description: str, as_json: bool,
) -> None:
    """Add the target NAME to project.yml.

    A name given by 'artifacts detect' needs nothing else:

        controlplane artifacts add pip-package

        controlplane artifacts add bundle --builder script --command ./bundle.sh
    """
    from dataclasses import asdict

    from devops_control_plane.core.services.artifacts.discovery import detect_artifact_targets
    from devops_control_plane.core.services.artifacts.engine import ArtifactTarget, add_target

    root = _resolve_project_root(ctx)
    found: dict = {}
    if builder is None:
        candidates = {c["name"]: c for c in detect_artifact_targets(root)}
        if name not in candidates:
            names = ", ".join(candidates) or "none"
            _fail(f"'{name}' isn't something found in this project ({names}). "
                  "Say how to build it with --builder", as_json)
        found = candidates[name]

    target = ArtifactTarget(
        name=name,
        kind=kind or found.get("kind", "local"),
        builder=builder or found["builder"],
        description=description or found.get("description", ""),
        build_target=build_target or found.get("build_target", ""),
        build_cmd=build_cmd or found.get("build_cmd", ""),
        output_dir=output_dir or found.get("output_dir", "") or "dist/",
        config=found.get("config", {}),
    )
    try:
        add_target(root, target)
    except ValueError as e:
        _fail(str(e), as_json)
    if as_json:
        click.echo(json.dumps({"ok": True, "target": asdict(target)}, indent=2))
        return
    click.secho(f"✅ Added {name} [{target.builder}]", fg="green")
    click.echo(f"   To build it: controlplane artifacts build {name}")


@artifacts.command()
@click.argument("name")
@_json_option
@click.pass_context
def remove(ctx: click.Context, name: str, as_json: bool) -> None:
    """Remove the target NAME from project.yml. What it built stays."""
    from devops_control_plane.core.services.artifacts.engine import remove_target

    try:
        remove_target(_resolve_project_root(ctx), name)
    except ValueError as e:
        _fail(str(e), as_json)
    if as_json:
        click.echo(json.dumps({"ok": True, "removed": name}, indent=2))
        return
    click.secho(f"✅ Removed {name} from project.yml", fg="green")


@artifacts.command()
@click.argument("names", nargs=-1)
@_json_option
@click.pass_context
def build(ctx: click.Context, names: tuple[str, ...], as_json: bool) -> None:
    """Build the targets NAMES, or all of them.

    It stops at the first that fails.
    """
    from devops_control_plane.core.services.artifacts.engine import (
        build_target_stream,
        get_targets,
    )

    root = _resolve_project_root(ctx)
    known = [t.name for t in get_targets(root)]
    if unknown := [name for name in names if name not in known]:
        _fail(f"Unknown target: {', '.join(unknown)}. "
              f"In project.yml: {', '.join(known) or 'none'}", as_json)
    if not known:
        _fail("No artifact targets in project.yml. Add one: controlplane artifacts detect", as_json)

    results = []
    for name in names or known:
        if not as_json:
            click.secho(f"\n🔨 {name}", fg="cyan", bold=True)
        done = _follow(build_target_stream(root, name), as_json)
        results.append({"target": name, "ok": done["ok"], "error": done.get("error", ""),
                        "duration_ms": done.get("total_ms", 0)})
        if not done["ok"]:
            break
        if not as_json:
            click.secho(f"   ✅ Built in {done.get('total_ms', 0) / 1000:.1f}s", fg="green")
    ok = all(r["ok"] for r in results)
    if as_json:
        click.echo(json.dumps({"ok": ok, "results": results}, indent=2))
    elif not ok:
        click.secho(f"   ❌ {results[-1]['error'] or 'Failed'}", fg="red")
    if not ok:
        sys.exit(1)


@artifacts.command()
@click.argument("name")
@click.option("--to", "destination", default=None,
              help="github-release, pypi, testpypi, npm, crates-io or rubygems. Without it, shows where it can go.")
@click.option("--version", default="", help="Version (default: the project's).")
@click.option("--tag", default="", help="Tag of the GitHub release (default: v<version>).")
@click.option("--notes", default=None,
              help="Notes of the GitHub release (default: from CHANGELOG.md, or the commits).")
@click.option("--file", "only", multiple=True, help="Publish only this file. Repeatable.")
@click.option("--yes", "-y", is_flag=True, help="Don't ask.")
@click.pass_context
def publish(
    ctx: click.Context, name: str, destination: str | None, version: str, tag: str,
    notes: str | None, only: tuple[str, ...], yes: bool,
) -> None:
    """Publish what the target NAME built.

    Shows the files and the destination, and asks first:

        controlplane artifacts publish pip-package --to testpypi
    """
    from devops_control_plane.core.services.artifacts.engine import (
        get_publishable_artifacts,
        publish_target_stream,
    )
    from devops_control_plane.core.services.artifacts.publishers import get_publisher
    from devops_control_plane.core.services.artifacts.release_notes import generate_release_notes

    root = _resolve_project_root(ctx)
    info = get_publishable_artifacts(root, name)
    if "error" in info:
        _fail(info["error"])
    options = {option["target"]: option for option in info["publish_options"]}
    if destination is None:
        click.secho(f"🚀 {name} can go to:", fg="cyan", bold=True)
        for target, option in options.items():
            click.echo(f"   {'✓' if option['available'] else '✗'} {target}  — {option['reason']}")
        return
    if destination not in options:
        _fail(f"'{destination}' isn't for this project. Choose among: {', '.join(options)}")
    if not options[destination]["available"]:
        _fail(f"{destination}: {options[destination]['reason']}")

    names = [a["name"] for a in info["artifacts"]]
    if missing := [f for f in only if f not in names]:
        _fail(f"Not in the output folder: {', '.join(missing)}")
    version = version or info["version"]
    publisher = get_publisher(destination)
    assert publisher is not None  # it's in the options
    chosen = only or publisher.choose(names, version)
    files = [a for a in info["artifacts"] if a["name"] in chosen]
    release = destination == "github-release"

    click.secho(f"🚀 {name} → {destination}", fg="cyan", bold=True)
    if publisher.packs_itself:
        click.echo(f"   Version: {version}, packed from the sources")
    else:
        if not files:
            _fail(f"Nothing to publish. Build it first: controlplane artifacts build {name}")
        click.echo(f"   Version: {version}")
        for artifact in files:
            click.echo(f"   {artifact['name']}  ({_size(artifact['size'])})")
    if release:
        tag = tag or f"v{version}"
        click.echo(f"   Creates the tag {tag} on the current commit if needed, and pushes it")
    if not yes:
        click.confirm("   Publish?", abort=True)

    if release and notes is None:
        notes = generate_release_notes(root, version)
    done = _follow(publish_target_stream(
        root, name, destination, version=version, release_notes=notes or "", tag_name=tag,
        only=only,
    ), as_json=False)
    if not done["ok"]:
        _fail(done.get("error") or "Failed")
    click.secho("   ✅ Published", fg="green")
