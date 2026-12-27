"""Pages build — build, merge, deploy, ci, status commands."""

from __future__ import annotations

import dataclasses
import json
import sys

import click

from . import _resolve_project_root, pages


@pages.command()
@click.argument("name")
@click.option(
    "--base-url", metavar="PATH",
    help="Path the site is published under, such as /my-repo. Without it, the build is for "
         "the dashboard's preview.",
)
@click.option("--json-output", "--json", "as_json", is_flag=True, help="Output as JSON.")
@click.pass_context
def build(ctx: click.Context, name: str, base_url: str | None, as_json: bool) -> None:
    """Build a page segment."""
    from devops_control_plane.core.services.pages_engine import build_segment

    project_root = _resolve_project_root(ctx)

    if not as_json:
        click.echo(f"🔨 Building segment: {name}...")
    try:
        result = build_segment(project_root, name, base_url=base_url)

        if as_json:
            click.echo(json.dumps(dataclasses.asdict(result), indent=2, default=str))
            if not result.ok:
                sys.exit(1)
            return

        if result.ok:
            click.secho(f"✅ Build succeeded: {name}", fg="green", bold=True)
            if result.output_dir:
                click.echo(f"   Output: {result.output_dir}")
            if result.duration_ms:
                click.echo(f"   Duration: {result.duration_ms / 1000:.1f}s")
        else:
            click.secho(f"❌ Build failed: {name}", fg="red", bold=True)
            if result.error:
                click.echo(f"   Error: {result.error}")
            sys.exit(1)
    except Exception as e:
        if as_json:
            click.echo(json.dumps({"error": str(e)}, indent=2))
        else:
            click.secho(f"❌ Build failed: {e}", fg="red")
        sys.exit(1)


@pages.command()
@click.option("--json-output", "--json", "as_json", is_flag=True, help="Output as JSON.")
@click.pass_context
def merge(ctx: click.Context, as_json: bool) -> None:
    """Merge all built segments into the final site output."""
    from devops_control_plane.core.services.pages_engine import merge_segments

    project_root = _resolve_project_root(ctx)

    try:
        result = merge_segments(project_root)
        if as_json:
            click.echo(json.dumps(result, indent=2, default=str))
            if not result["segments_merged"]:
                sys.exit(1)
        else:
            if result["segments_merged"]:
                click.secho("✅ Segments merged", fg="green", bold=True)
                click.echo(f"   Output: {result['merged_dir']}")
            else:
                click.secho("❌ Nothing to merge", fg="red", bold=True)
            for error in result["errors"]:
                click.secho(f"   ⚠️  {error}", fg="yellow")
            if not result["segments_merged"]:
                sys.exit(1)
    except Exception as e:
        if as_json:
            click.echo(json.dumps({"error": str(e)}, indent=2))
        else:
            click.secho(f"❌ Merge failed: {e}", fg="red")
        sys.exit(1)


@pages.command()
@click.option("--json-output", "--json", "as_json", is_flag=True, help="Output as JSON.")
@click.pass_context
def deploy(ctx: click.Context, as_json: bool) -> None:
    """Deploy merged site to GitHub Pages (gh-pages branch)."""
    from devops_control_plane.core.services.pages_engine import deploy_to_ghpages

    project_root = _resolve_project_root(ctx)

    if not as_json:
        click.echo("🚀 Deploying to GitHub Pages...")
    try:
        result = deploy_to_ghpages(project_root)
        if as_json:
            click.echo(json.dumps(result, indent=2, default=str))
            if not result.get("ok"):
                sys.exit(1)
        else:
            if result.get("ok"):
                click.secho("✅ Deployed to gh-pages", fg="green", bold=True)
                if result.get("output"):
                    click.echo(result["output"])
            else:
                click.secho("❌ Deployment failed", fg="red", bold=True)
                if result.get("error"):
                    click.echo(f"   Error: {result['error']}")
                sys.exit(1)
    except Exception as e:
        if as_json:
            click.echo(json.dumps({"error": str(e)}, indent=2))
        else:
            click.secho(f"❌ Deployment failed: {e}", fg="red")
        sys.exit(1)


@pages.command("ci")
@click.option("--json-output", "--json", "as_json", is_flag=True, help="Output as JSON.")
@click.pass_context
def generate_ci(ctx: click.Context, as_json: bool) -> None:
    """Generate a GitHub Actions CI workflow for Pages."""
    from devops_control_plane.core.services.pages_engine import generate_ci_workflow

    project_root = _resolve_project_root(ctx)

    try:
        result = generate_ci_workflow(project_root)
        if as_json:
            click.echo(json.dumps(result, indent=2, default=str))
            if not result.get("ok"):
                sys.exit(1)
        else:
            if result.get("ok"):
                click.secho("✅ CI workflow generated", fg="green", bold=True)
                click.echo(f"   Path: {result['path']}")
            else:
                click.secho(f"❌ {result.get('error', 'Workflow generation failed')}", fg="red")
                sys.exit(1)
    except Exception as e:
        if as_json:
            click.echo(json.dumps({"error": str(e)}, indent=2))
        else:
            click.secho(f"❌ {e}", fg="red")
        sys.exit(1)


@pages.command("status")
@click.option("--json-output", "--json", "as_json", is_flag=True, help="Output as JSON.")
@click.pass_context
def build_status(ctx: click.Context, as_json: bool) -> None:
    """Show build status for all segments."""
    from devops_control_plane.core.services.pages_engine import get_build_status, get_segments

    project_root = _resolve_project_root(ctx)
    # A successful build leaves a build.json; anything else is not built yet.
    result: dict[str, dict] = {}
    for segment in get_segments(project_root):
        meta = get_build_status(project_root, segment.name)
        result[segment.name] = {"state": "built", **meta} if meta else {"state": "pending"}

    if as_json:
        click.echo(json.dumps(result, indent=2, default=str))
        return

    if not result:
        click.secho("No page segments configured.", fg="yellow")
        return

    click.secho("📊 Build Status:", fg="cyan", bold=True)
    for name, status in result.items():
        icon = "✅" if status["state"] == "built" else "⬜"
        click.echo(f"   {icon} {name}: {status['state']}")
    click.echo()
