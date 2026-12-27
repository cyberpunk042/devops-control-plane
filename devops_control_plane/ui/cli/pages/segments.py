"""Pages segments — list, add, remove commands."""

from __future__ import annotations

import dataclasses
import json
import sys

import click

from . import _resolve_project_root, pages


@pages.command("list")
@click.option("--json-output", "--json", "as_json", is_flag=True, help="Output as JSON.")
@click.pass_context
def list_segments(ctx: click.Context, as_json: bool) -> None:
    """List all configured page segments."""
    from devops_control_plane.core.services.pages_engine import get_segments

    project_root = _resolve_project_root(ctx)
    segments = get_segments(project_root)

    if as_json:
        click.echo(json.dumps([dataclasses.asdict(s) for s in segments], indent=2, default=str))
        return

    if not segments:
        click.secho("No page segments configured.", fg="yellow")
        click.echo("   Use 'pages add' to create one.")
        return

    click.secho(f"📄 Page segments ({len(segments)}):", fg="cyan", bold=True)
    for seg in segments:
        click.echo(f"   • {seg.name} [{seg.builder}] → {seg.source}")
    click.echo()


@pages.command()
@click.argument("name")
@click.option("--builder", "-b", required=True, help="Builder type (docusaurus, mkdocs, hugo, etc.).")
@click.option("--source", "-s", required=True, type=click.Path(), help="Source directory.")
@click.option("--output", "-o", type=click.Path(), default=None, help="Output directory of the build command (custom builder only).")
@click.option("--json-output", "--json", "as_json", is_flag=True, help="Output as JSON.")
@click.pass_context
def add(ctx: click.Context, name: str, builder: str, source: str, output: str | None, as_json: bool) -> None:
    """Add a new page segment."""
    from devops_control_plane.core.services.pages_builders import SegmentConfig
    from devops_control_plane.core.services.pages_engine import add_segment

    # Every other builder writes to its own workspace and has no such setting.
    if output and builder != "custom":
        raise click.UsageError("--output is only supported by the 'custom' builder.")

    project_root = _resolve_project_root(ctx)
    segment = SegmentConfig(
        name=name,
        source=source,
        builder=builder,
        path=f"/{name}",
        config={"output_dir": output} if output else {},
    )

    try:
        add_segment(project_root, segment)
        if as_json:
            click.echo(json.dumps(dataclasses.asdict(segment), indent=2, default=str))
        else:
            click.secho(f"✅ Added segment: {name}", fg="green", bold=True)
            click.echo(f"   Builder: {builder}")
            click.echo(f"   Source: {source}")
    except Exception as e:
        click.secho(f"❌ {e}", fg="red")
        sys.exit(1)


@pages.command()
@click.argument("name")
@click.pass_context
def remove(ctx: click.Context, name: str) -> None:
    """Remove a page segment."""
    from devops_control_plane.core.services.pages_engine import remove_segment

    project_root = _resolve_project_root(ctx)

    try:
        remove_segment(project_root, name)
        click.secho(f"✅ Removed segment: {name}", fg="green")
    except Exception as e:
        click.secho(f"❌ {e}", fg="red")
        sys.exit(1)
