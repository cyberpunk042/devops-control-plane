"""
CLI commands for the modules and environments of project.yml.

Thin wrappers over ``devops_control_plane.core.services.project_file``.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import click

_json_option = click.option(
    "--json-output", "--json", "as_json", is_flag=True, help="Output as JSON.",
)


def _project_file(ctx: click.Context) -> Path | None:
    from devops_control_plane.core.config.loader import find_project_file

    config_path: Path | None = ctx.obj.get("config_path")
    return config_path or find_project_file()


def _no_project() -> dict:
    from devops_control_plane.core.config.loader import NO_PROJECT

    return {"error": NO_PROJECT}


def _show(result: dict, as_json: bool, message: str) -> None:
    """Print a result, and end the program if it's an error."""
    if as_json:
        click.echo(json.dumps(result, indent=2))
    elif "error" in result:
        click.secho(f"❌ {result['error']}", fg="red")
    else:
        click.secho(f"✅ {message}", fg="green")
    if "error" in result:
        sys.exit(1)


@click.group()
def module() -> None:
    """Add or remove modules in project.yml."""


@module.command("add")
@click.argument("folder")
@click.option("--name", default="", help="Module name (default: the folder's).")
@click.option("--stack", default="", help="Stack (default: detected).")
@click.option("--domain", default="", help="Domain (default: the stack's).")
@click.option("--description", default="", help="Description.")
@_json_option
@click.pass_context
def module_add(
    ctx: click.Context, folder: str, name: str, stack: str, domain: str, description: str,
    as_json: bool,
) -> None:
    """Add the module in FOLDER.

    Example: controlplane config module add services/api
    """
    from devops_control_plane.core.services.project_file import add_module

    path = _project_file(ctx)
    result = add_module(
        path, Path(folder), name=name, stack=stack, domain=domain, description=description,
    ) if path else _no_project()
    added = result.get("module", {})
    _show(result, as_json, f"Added {added.get('name')} [{added.get('stack', '?')}]  → {added.get('path')}")
    if not as_json and not added.get("stack"):
        click.secho("   No stack recognised: 'run' has nothing to do there. "
                    "Set one with --stack or in project.yml.", fg="yellow")


@module.command("remove")
@click.argument("name")
@_json_option
@click.pass_context
def module_remove(ctx: click.Context, name: str, as_json: bool) -> None:
    """Remove the module NAME from project.yml. Its files stay."""
    from devops_control_plane.core.services.project_file import remove_module

    path = _project_file(ctx)
    result = remove_module(path, name) if path else _no_project()
    _show(result, as_json, f"Removed {name} from project.yml. Its files are still there.")


@click.group()
def env() -> None:
    """Add or remove environments in project.yml."""


@env.command("add")
@click.argument("name")
@click.option("--description", default="", help="Description.")
@click.option("--default", is_flag=True, help="Use it when no environment is chosen.")
@_json_option
@click.pass_context
def env_add(
    ctx: click.Context, name: str, description: str, default: bool, as_json: bool,
) -> None:
    """Add the environment NAME.

    Example: controlplane config env add staging
    """
    from devops_control_plane.core.services.project_file import add_environment

    path = _project_file(ctx)
    result = (
        add_environment(path, name, description=description, default=default)
        if path else _no_project()
    )
    _show(result, as_json, f"Added {name}{' (default)' if default else ''}")
    if not as_json:
        click.echo(f"   Its variables: controlplane vault create --env {name}")


@env.command("remove")
@click.argument("name")
@_json_option
@click.pass_context
def env_remove(ctx: click.Context, name: str, as_json: bool) -> None:
    """Remove the environment NAME from project.yml. Its .env files stay."""
    from devops_control_plane.core.services.project_file import remove_environment

    path = _project_file(ctx)
    result = remove_environment(path, name) if path else _no_project()
    _show(result, as_json, f"Removed {name} from project.yml")
    if not as_json and result.get("kept_files"):
        click.echo(f"   Still there: {', '.join(result['kept_files'])}")
