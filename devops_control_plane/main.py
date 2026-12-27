"""
DevOps Control Plane — CLI entrypoint.

Usage:
    python -m devops_control_plane.main --help
    python -m devops_control_plane.main status
    python -m devops_control_plane.main config check
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any

import click
import yaml

from devops_control_plane import __version__
from devops_control_plane.core.config.loader import ConfigError
from devops_control_plane.core.observability.logging_config import setup_logging
from devops_control_plane.ui.cli.artifacts import artifacts
from devops_control_plane.ui.cli.audit import audit
from devops_control_plane.ui.cli.backup import backup
from devops_control_plane.ui.cli.changelog import changelog
from devops_control_plane.ui.cli.ci import ci
from devops_control_plane.ui.cli.config import env as config_env, module as config_module
from devops_control_plane.ui.cli.content import content
from devops_control_plane.ui.cli.dns import dns
from devops_control_plane.ui.cli.docker import docker
from devops_control_plane.ui.cli.docs import docs
from devops_control_plane.ui.cli.git import git
from devops_control_plane.ui.cli.infra import infra
from devops_control_plane.ui.cli.k8s import k8s
from devops_control_plane.ui.cli.menu import menu
from devops_control_plane.ui.cli.metrics import metrics
from devops_control_plane.ui.cli.packages import packages
from devops_control_plane.ui.cli.pages import pages
from devops_control_plane.ui.cli.posture import posture
from devops_control_plane.ui.cli.quality import quality
from devops_control_plane.ui.cli.scripts import scripts
from devops_control_plane.ui.cli.secrets import secrets
from devops_control_plane.ui.cli.security import security
from devops_control_plane.ui.cli.terraform import terraform
from devops_control_plane.ui.cli.testing import testing
from devops_control_plane.ui.cli.vault import vault


class _Cli(click.Group):
    """Shows a problem with project.yml as a message, whatever the command."""

    def parse_args(self, ctx: click.Context, args: list[str]) -> list[str]:
        ctx.meta["as_json"] = not {"--json", "--json-output"}.isdisjoint(args)
        return super().parse_args(ctx, args)

    def invoke(self, ctx: click.Context) -> Any:
        try:
            return super().invoke(ctx)
        except (ConfigError, yaml.YAMLError) as e:
            message = str(e) if isinstance(e, ConfigError) else f"Invalid YAML: {e}"
            if ctx.meta["as_json"]:
                click.echo(json.dumps({"error": message}, indent=2))
            else:
                click.secho(f"❌ {message}", fg="red", err=True)
            sys.exit(1)


@click.group(cls=_Cli)
@click.version_option(version=__version__, prog_name="controlplane")
@click.option("--verbose", "-v", is_flag=True, help="Enable verbose output.")
@click.option("--quiet", "-q", is_flag=True, help="Suppress non-essential output.")
@click.option("--debug", is_flag=True, help="Enable debug logging (very verbose).")
@click.option(
    "--config",
    "-c",
    "config_path",
    type=click.Path(exists=False),
    default=None,
    help="Path to project.yml (default: auto-detect).",
)
@click.pass_context
def cli(
    ctx: click.Context,
    verbose: bool,
    quiet: bool,
    debug: bool,
    config_path: str | None,
) -> None:
    """DevOps Control Plane — manage your project infrastructure."""
    ctx.ensure_object(dict)
    ctx.obj["verbose"] = verbose
    ctx.obj["quiet"] = quiet
    ctx.obj["debug"] = debug
    ctx.obj["config_path"] = Path(config_path) if config_path else None

    # Register project root in core context (used by all core services for audit)
    from devops_control_plane.core.config.loader import find_project_file
    from devops_control_plane.core.context import set_project_root as _set_ctx_root
    _cfg = ctx.obj["config_path"] or find_project_file()
    _set_ctx_root(_cfg.parent.resolve() if _cfg else Path.cwd())

    # ── Logging setup (once, at process start) ──────────────────
    if debug:
        level = "DEBUG"
    elif verbose:
        level = "INFO"
    elif quiet:
        level = "ERROR"
    else:
        level = os.environ.get("DCP_LOG_LEVEL", "WARNING")

    setup_logging(
        level=level,
        log_file=os.environ.get("DCP_LOG_FILE"),
        log_file_level=os.environ.get("DCP_LOG_FILE_LEVEL"),
        quiet_third_party=not debug,
    )


@cli.command()
@click.option("--name", default="", help="Project name (default: the folder's).")
@click.option("--yes", "-y", is_flag=True, help="Don't ask, write the file.")
@click.option("--dry-run", is_flag=True, help="Show what would be written, and stop.")
@click.option("--json-output", "--json", "as_json", is_flag=True,
              help="Output as JSON. Writes only with --yes.")
@click.pass_context
def init(ctx: click.Context, name: str, yes: bool, dry_run: bool, as_json: bool) -> None:
    """Create project.yml for the current folder, from the modules found in it."""
    from devops_control_plane.core.context import set_project_root
    from devops_control_plane.core.use_cases.init import plan_init, write_project

    def fail(message: str) -> None:
        if as_json:
            click.echo(json.dumps({"error": message}, indent=2))
        else:
            click.secho(f"❌ {message}", fg="red")
        sys.exit(1)

    if ctx.obj.get("config_path"):
        fail("init works on the current folder: --config doesn't apply")

    # The folder may be inside another project, which must not get the records
    set_project_root(Path.cwd())
    try:
        plan = plan_init(Path.cwd(), name)
    except FileExistsError as e:
        fail(str(e))
        return

    write = yes and not dry_run
    if as_json:
        output = {"path": str(plan.path), "written": write, "config": plan.config()}
        if write:
            result = write_project(plan)
            if "error" in result:
                fail(result["error"])
        click.echo(json.dumps(output, indent=2))
        return

    click.secho(f"\n📋 {plan.name}", fg="cyan", bold=True)
    if plan.repository:
        click.echo(f"   📦 {plan.repository}")
    click.echo()
    if plan.modules:
        click.secho(f"   Modules found: {len(plan.modules)}", bold=True)
        for module in plan.modules:
            click.echo(f"     • {module.name} [{module.effective_stack}]  → {module.path}")
    else:
        click.secho("   No modules found. You can add them to project.yml yourself.", fg="yellow")
    if plan.parent:
        click.echo()
        click.secho(f"   ⚠️  This folder is part of the project in {plan.parent}", fg="yellow")
    click.echo()

    if dry_run:
        click.echo("   Nothing was written (dry run).\n")
        return
    if not yes:
        if not name:
            plan.name = click.prompt("   Project name", default=plan.name).strip()
        if not click.confirm(f"   Write {plan.path.name}?", default=True):
            click.echo("   Nothing was written.")
            return

    result = write_project(plan)
    if "error" in result:
        fail(result["error"])
    click.secho(f"✅ Created {plan.path}", fg="green", bold=True)
    click.echo("   Next: controlplane detect              # check the modules")
    click.echo("         controlplane run test --dry-run  # see what can run")
    click.echo("         controlplane web                 # open the dashboard\n")


@cli.command()
@click.option("--json-output", "--json", "as_json", is_flag=True, help="Output as JSON.")
@click.pass_context
def status(ctx: click.Context, as_json: bool) -> None:
    """Show project status summary."""
    from devops_control_plane.core.use_cases.status import get_status

    result = get_status(config_path=ctx.obj.get("config_path"))

    if as_json:
        click.echo(json.dumps(result.to_dict(), indent=2))
        return

    if result.error:
        click.secho(f"❌ {result.error}", fg="red")
        sys.exit(1)

    project = result.project
    assert project is not None  # guaranteed after error check above
    quiet = ctx.obj.get("quiet", False)

    if not quiet:
        click.secho(f"\n📋 {project.name}", fg="cyan", bold=True)
        if project.description:
            click.echo(f"   {project.description}")
        if project.repository:
            click.echo(f"   📦 {project.repository}")
        click.echo()

    # Modules
    click.secho(f"   Modules: {result.module_count}", fg="white", bold=True)
    for mod in project.modules:
        stack_label = f" [{mod.stack}]" if mod.stack else ""
        domain_label = f" ({mod.domain})" if mod.domain != "service" else ""
        # Check if detected
        state_marker = ""
        if result.state and mod.name in result.state.modules:
            ms = result.state.modules[mod.name]
            if ms.detected:
                state_marker = " ✓"
        click.echo(f"     • {mod.name}{stack_label}{domain_label}{state_marker}  → {mod.path}")

    # Environments
    if project.environments:
        click.echo()
        click.secho(f"   Environments: {result.environment_count}", fg="white", bold=True)
        for env in project.environments:
            marker = " ← active" if env.name == result.current_environment else ""
            default = " (default)" if env.default else ""
            click.echo(f"     • {env.name}{default}{marker}")

    # Last operation
    if result.state and result.state.last_operation.operation_id:
        op = result.state.last_operation
        click.echo()
        click.secho("   Last operation:", fg="white", bold=True)
        status_color = {"ok": "green", "partial": "yellow", "failed": "red"}.get(
            op.status, "white"
        )
        click.echo(f"     {op.automation} — ", nl=False)
        click.secho(op.status, fg=status_color)
        if op.ended_at:
            click.echo(f"     at {op.ended_at}")

    click.echo()


@cli.group()
def config() -> None:
    """Check and change project.yml, and set the dashboard's password."""


config.add_command(config_module)
config.add_command(config_env)


@config.command("password")
@click.option("--remove", is_flag=True, help="Open the dashboard without a password.")
def config_password(remove: bool) -> None:
    """Set the password of your dashboards.

    It's yours, not the project's: it protects every dashboard you start on this
    computer, and running ones at once. Changing it logs everyone out.
    """
    from devops_control_plane.core.services import web_password

    if remove:
        removed = web_password.remove()
        click.echo("✅ Password removed" if removed else "There was no password")
    else:
        password = click.prompt("New password", hide_input=True, confirmation_prompt=True)
        try:
            web_password.save(password)
        except ValueError as e:
            raise click.ClickException(str(e)) from e
        click.secho("✅ The dashboard now asks for this password", fg="green")
    if web_password.ENV_VAR in os.environ:
        click.secho(f"⚠️  {web_password.ENV_VAR} is set, and replaces it", fg="yellow")


@config.command("check")
@click.option("--json-output", "--json", "as_json", is_flag=True, help="Output as JSON.")
@click.pass_context
def config_check(ctx: click.Context, as_json: bool) -> None:
    """Validate project.yml configuration."""
    from devops_control_plane.core.use_cases.config_check import check_config

    result = check_config(config_path=ctx.obj.get("config_path"))

    if as_json:
        click.echo(json.dumps(result.to_dict(), indent=2))
        sys.exit(0 if result.valid else 1)
        return

    if result.valid:
        assert result.project is not None  # guaranteed when valid
        click.secho("✅ Configuration is valid", fg="green", bold=True)
        click.echo(f"   Project: {result.project.name}")
        click.echo(f"   Modules: {len(result.project.modules)}")
        click.echo(f"   Environments: {len(result.project.environments)}")
    else:
        click.secho("❌ Configuration errors:", fg="red", bold=True)
        for err in result.errors:
            click.echo(f"   • {err}")

    if result.warnings:
        click.echo()
        click.secho("⚠️  Warnings:", fg="yellow")
        for warn in result.warnings:
            click.echo(f"   • {warn}")

    if not result.valid:
        click.echo()
        sys.exit(1)

    click.echo()


@cli.command()
@click.option("--json-output", "--json", "as_json", is_flag=True, help="Output as JSON.")
@click.option("--no-save", is_flag=True, help="Don't save detection results to state.")
@click.pass_context
def detect(ctx: click.Context, as_json: bool, no_save: bool) -> None:
    """Detect modules and match stacks in the project."""
    from devops_control_plane.core.use_cases.detect import run_detect

    result = run_detect(
        config_path=ctx.obj.get("config_path"),
        save=not no_save,
    )

    if as_json:
        click.echo(json.dumps(result.to_dict(), indent=2))
        return

    if result.error:
        click.secho(f"❌ {result.error}", fg="red")
        sys.exit(1)

    detection = result.detection
    assert detection is not None
    assert result.project is not None

    click.secho(f"\n🔍 Detection: {result.project.name}", fg="cyan", bold=True)
    click.echo(f"   Stacks loaded: {result.stacks_loaded}")
    click.echo(
        f"   Modules: {detection.total_detected}/{detection.total_modules} detected"
    )
    click.echo()

    for module in detection.modules:
        if module.detected:
            stack_label = f"[{module.effective_stack}]" if module.effective_stack else "[?]"
            version_label = f" v{module.version}" if module.version else ""
            lang_label = f" ({module.language})" if module.language else ""
            click.secho(f"   ✓ {module.name} ", fg="green", nl=False)
            click.echo(f"{stack_label}{version_label}{lang_label}  → {module.path}")
        else:
            click.secho(f"   ✗ {module.name} ", fg="red", nl=False)
            click.echo(f"(not found)  → {module.path}")

    if detection.unmatched_refs:
        click.echo()
        click.secho("   ⚠️  Missing module paths:", fg="yellow")
        for name in detection.unmatched_refs:
            click.echo(f"     • {name}")

    if detection.extra_detections:
        click.echo()
        click.secho("   ⚠️  Found, but not in project.yml:", fg="yellow")
        for module in detection.extra_detections:
            click.echo(f"     • {module.name} [{module.effective_stack}]  → {module.path}")

    if result.state_saved:
        click.echo()
        click.secho("   💾 State saved to .state/current.json", fg="cyan")

    click.echo()


@cli.command()
@click.argument("capability")
@click.option("--json-output", "--json", "as_json", is_flag=True, help="Output as JSON.")
@click.option("--module", "-m", "modules", multiple=True, help="Target specific modules.")
@click.option("--env", "environment", default=None,
              help="Environment, given to the commands as DCP_ENV (default: the project's).")
@click.option("--timeout", type=click.IntRange(min=0), default=None, metavar="SECONDS",
              help="Time given to each command, 0 for no limit (default: the project's, or 300).")
@click.option("--dry-run", is_flag=True, help="Plan but don't execute.")
@click.option("--mock", is_flag=True, help="Use mock adapter (no real execution).")
@click.pass_context
def run(
    ctx: click.Context,
    capability: str,
    as_json: bool,
    modules: tuple[str, ...],
    environment: str | None,
    timeout: int | None,
    dry_run: bool,
    mock: bool,
) -> None:
    """Run a capability across project modules.

    Examples:

        controlplane run test

        controlplane run lint --module api --module web

        controlplane run build --dry-run
    """
    from devops_control_plane.core.use_cases.run import run_automation

    result = run_automation(
        capability=capability,
        config_path=ctx.obj.get("config_path"),
        modules=list(modules) if modules else None,
        environment=environment,
        dry_run=dry_run,
        mock_mode=mock,
        has_terminal=not as_json,
        timeout=timeout,
    )

    if as_json:
        click.echo(json.dumps(result.to_dict(), indent=2))
        if result.error or (result.report and result.report.failed > 0):
            sys.exit(1)
        return

    if result.error:
        click.secho(f"❌ {result.error}", fg="red")
        sys.exit(1)

    report = result.report
    assert report is not None
    assert result.project is not None

    mode_label = "[dry-run] " if dry_run else "[mock] " if mock else ""
    click.secho(
        f"\n⚡ {mode_label}{capability} — {result.project.name}",
        fg="cyan",
        bold=True,
    )
    click.echo(
        f"   Modules: {result.modules_targeted} | "
        f"Actions: {report.total}"
    )
    click.echo()

    # Per-module results
    for module_name, receipts in report.module_receipts.items():
        for receipt in receipts:
            if receipt.ok:
                click.secho(f"   ✓ {module_name}", fg="green", nl=False)
                timing = f" ({receipt.duration_ms}ms)" if receipt.duration_ms else ""
                click.echo(f"{timing}")
                if ctx.obj.get("verbose") and receipt.output:
                    for line in receipt.output.split("\n")[:10]:
                        click.echo(f"     │ {line}")
            elif receipt.failed:
                click.secho(f"   ✗ {module_name}", fg="red", nl=False)
                timing = f" ({receipt.duration_ms}ms)" if receipt.duration_ms else ""
                click.echo(f"{timing}")
                for line in receipt.explain(None if ctx.obj.get("verbose") else 20):
                    click.echo(f"     │ {line}")
            else:
                click.secho(f"   ⊘ {module_name} ", fg="yellow", nl=False)
                click.echo(f"({receipt.output})")

    # Summary
    click.echo()
    status_color = {"ok": "green", "partial": "yellow", "failed": "red"}.get(
        report.status, "white"
    )
    ran = report.total - report.skipped
    summary = f"{report.succeeded}/{ran} succeeded" if ran else "nothing was run"
    if dry_run and report.skipped:
        summary = f"{report.skipped} command(s) would run"
        if report.failed:
            summary += f", {report.failed} can't"
    click.secho(
        f"   Result: {summary}",
        fg=status_color,
        bold=True,
    )

    if report.failed > 0:
        click.echo()
        sys.exit(1)

    click.echo()



@cli.command()
@click.option("--json-output", "--json", "as_json", is_flag=True, help="Output as JSON.")
@click.pass_context
def health(ctx: click.Context, as_json: bool) -> None:
    "Show system health — circuit breakers, retry queue, components."
    from devops_control_plane.core.observability.health import check_system_health
    from devops_control_plane.core.reliability.circuit_breaker import CircuitBreakerRegistry
    from devops_control_plane.core.reliability.retry_queue import RetryQueue

    config_path: Path | None = ctx.obj.get("config_path")
    if config_path is None:
        from devops_control_plane.core.config.loader import find_project_file

        config_path = find_project_file()

    project_root = config_path.parent.resolve() if config_path else Path.cwd()

    # Initialize components
    cb_registry = CircuitBreakerRegistry()
    retry_path = project_root / ".state" / "retry_queue.json"
    retry_q = RetryQueue(path=retry_path)

    system_health = check_system_health(
        cb_registry=cb_registry,
        retry_queue=retry_q,
    )

    if as_json:
        click.echo(json.dumps(system_health.to_dict(), indent=2))
        return

    # Pretty output
    status_icons = {
        "healthy": ("💚", "green"),
        "degraded": ("🟡", "yellow"),
        "unhealthy": ("🔴", "red"),
        "unknown": ("❔", "white"),
    }
    icon, color = status_icons.get(system_health.status, ("❔", "white"))

    click.echo()
    click.secho(f"{icon} System Health: {system_health.status.upper()}", fg=color, bold=True)
    click.echo(f"   {system_health.timestamp}")
    click.echo()

    for component in system_health.components:
        c_icon, c_color = status_icons.get(component.status, ("❔", "white"))
        click.secho(f"   {c_icon} {component.name}", fg=c_color, bold=True)
        click.echo(f"      {component.message}")

        if ctx.obj.get("verbose") and component.details:
            for key, val in component.details.items():
                if key == "items":
                    continue
                click.echo(f"      {key}: {val}")

    click.echo()



@cli.command()
@click.option("--host", default=None, help="Bind address (default: from project.yml or 127.0.0.1).")
@click.option("--port", "-p", default=None, type=int, help="Port number (default: from project.yml or 8000).")
@click.option("--mock", is_flag=True, help="Use mock adapter (no real execution).")
@click.option("--timing", is_flag=True, help="Enable request timing diagnostics (prints summary on Ctrl+C).")
@click.option("--debug-startup", is_flag=True, help="Profile startup — show timing for each initialization step.")
@click.pass_context
def web(ctx: click.Context, host: str | None, port: int | None, mock: bool, timing: bool, debug_startup: bool) -> None:
    "Start the web admin dashboard."
    try:
        from devops_control_plane.ui.web.server import create_app, run_server
    except ModuleNotFoundError as exc:
        if exc.name != "flask":
            raise
        raise click.ClickException(
            "The web dashboard needs the 'web' extra. Install it with one of:\n"
            '  uv tool install "devops-control-plane[web]"\n'
            '  pip install "devops-control-plane[web]"'
        ) from exc

    config_path: Path | None = ctx.obj.get("config_path")
    if config_path is None:
        from devops_control_plane.core.config.loader import find_project_file

        config_path = find_project_file()

    project_root = config_path.parent.resolve() if config_path else Path.cwd()

    app = create_app(
        project_root=project_root,
        config_path=config_path,
        mock_mode=mock,
        debug_startup=debug_startup,
    )

    # Enable request timing diagnostics
    if timing:
        from devops_control_plane.ui.web.request_timing import enable as enable_timing
        enable_timing(app)
        click.secho("   ⏱  Timing mode ON — press Ctrl+C for summary", fg="cyan")

    debug = ctx.obj.get("debug", False)

    click.echo()
    click.secho("⚡ DevOps Control Plane — Web Admin", bold=True)
    click.echo(f"   Project:   {project_root}")
    if port is not None:
        click.echo(f"   Port:      {port} (CLI override)")
    if mock:
        click.secho("   Mode: mock (no real execution)", fg="yellow")
    if debug:
        click.secho("   Logging: DEBUG (all output)", fg="yellow")
    click.echo()

    run_server(app, host=host, port=port, debug=debug)


# ── Register sub-command groups from devops_control_plane/ui/cli/ ──────────────────


cli.add_command(menu)
cli.add_command(vault)
cli.add_command(content)
cli.add_command(pages)
cli.add_command(git)
cli.add_command(backup)
cli.add_command(artifacts)
cli.add_command(changelog)
cli.add_command(secrets)
cli.add_command(docker)
cli.add_command(ci)
cli.add_command(packages)
cli.add_command(infra)
cli.add_command(quality)
cli.add_command(metrics)
cli.add_command(security)
cli.add_command(docs)
cli.add_command(testing)
cli.add_command(k8s)
cli.add_command(terraform)
cli.add_command(dns)
cli.add_command(audit)
cli.add_command(scripts)
cli.add_command(posture)


if __name__ == "__main__":
    cli()
