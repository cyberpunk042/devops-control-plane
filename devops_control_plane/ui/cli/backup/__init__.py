"""
CLI commands for Backup & Restore.

Thin wrappers over ``devops_control_plane.core.services.backup_ops``.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import click


def _resolve_project_root(ctx: click.Context) -> Path:
    """Resolve project root from context or CWD."""
    config_path: Path | None = ctx.obj.get("config_path")
    if config_path is None:
        from devops_control_plane.core.config.loader import find_project_file

        config_path = find_project_file()
    return config_path.parent.resolve() if config_path else Path.cwd()


@click.group()
def backup() -> None:
    """Backup & Restore — create, list, preview, and restore archives."""


@backup.command()
@click.argument("folder")
@click.argument("paths", nargs=-1, required=True)
@click.option("--label", "-l", default="cli_export", help="Backup label.")
@click.option("--decrypt-enc", is_flag=True, help="Decrypt .enc files into archive.")
@click.option("--encrypt", is_flag=True, help="Encrypt the entire archive.")
@click.option("--name", "custom_name", default="", help="Custom archive name.")
@click.option("--json-output", "--json", "as_json", is_flag=True, help="Output as JSON.")
@click.pass_context
def create(
    ctx: click.Context,
    folder: str,
    paths: tuple[str, ...],
    label: str,
    decrypt_enc: bool,
    encrypt: bool,
    custom_name: str,
    as_json: bool,
) -> None:
    """Create a backup archive from selected paths.

    FOLDER is the target folder (backup stored in FOLDER/.backup/).
    PATHS are relative paths to include.

    Examples:

        controlplane backup create docs docs/guides docs/api

        controlplane backup create content content/ --encrypt
    """
    from devops_control_plane.core.services.backup.ops import create_backup

    project_root = _resolve_project_root(ctx)
    result = create_backup(
        project_root,
        folder,
        list(paths),
        label=label,
        decrypt_enc=decrypt_enc,
        encrypt_archive_flag=encrypt,
        custom_name=custom_name,
    )

    if as_json:
        click.echo(json.dumps(result, indent=2))
        if "error" in result:
            sys.exit(1)
        return

    if "error" in result:
        click.secho(f"❌ {result['error']}", fg="red")
        sys.exit(1)

    click.secho(f"✅ Backup created: {result['filename']}", fg="green", bold=True)
    click.echo(f"   Path: {result.get('full_path', '?')}")
    click.echo(f"   Size: {result.get('size_bytes', 0):,} bytes")
    manifest = result.get("manifest", {})
    stats = manifest.get("stats", {})
    click.echo(f"   Files: {stats.get('total_files', '?')}")
    if result.get("encrypted"):
        click.echo("   🔒 Encrypted")


@backup.command("list")
@click.argument("folder")
@click.option("--check-release", is_flag=True, help="Cross-ref with GitHub Release.")
@click.option("--json-output", "--json", "as_json", is_flag=True, help="Output as JSON.")
@click.pass_context
def list_backups_cmd(ctx: click.Context, folder: str, check_release: bool, as_json: bool) -> None:
    """List backups in a folder's .backup/ directory."""
    from devops_control_plane.core.services.backup.ops import list_backups

    project_root = _resolve_project_root(ctx)
    result = list_backups(project_root, folder, check_release=check_release)

    if as_json:
        click.echo(json.dumps(result, indent=2))
        return

    backups = result.get("backups", [])
    if not backups:
        click.secho(f"No backups found in {folder}/.backup/", fg="yellow")
        return

    click.secho(f"📦 Backups in {folder} ({len(backups)}):", fg="cyan", bold=True)
    for b in backups:
        enc = " 🔒" if b.get("encrypted") else ""
        git = " 📌" if b.get("git_tracked") else ""
        size_kb = b.get("size_bytes", 0) / 1024
        click.echo(f"   {b['filename']}{enc}{git}  ({size_kb:.0f} KB)")
    archive = Path(folder) / ".backup" / backups[0]["filename"]
    click.echo(f"\n   To restore: controlplane backup restore {archive}\n")


@backup.command()
@click.argument("path")
@click.option("--json-output", "--json", "as_json", is_flag=True, help="Output as JSON.")
@click.pass_context
def preview(ctx: click.Context, path: str, as_json: bool) -> None:
    """Preview the file tree inside a backup archive."""
    from devops_control_plane.core.services.backup.ops import preview_backup

    project_root = _resolve_project_root(ctx)
    result = preview_backup(project_root, path)

    if as_json:
        click.echo(json.dumps(result, indent=2))
        if "error" in result:
            sys.exit(1)
        return

    if "error" in result:
        click.secho(f"❌ {result['error']}", fg="red")
        sys.exit(1)

    files = result.get("files", [])
    click.secho(f"📋 Archive: {result.get('backup_path', '?')}", fg="cyan", bold=True)
    if result.get("encrypted"):
        click.echo("   🔒 Encrypted archive")
    click.echo(f"   Files: {result.get('total', 0)}")
    click.echo()

    for f in files:
        size_kb = f.get("size", 0) / 1024
        click.echo(f"   {f['path']:50s} [{f.get('type', '?'):6s}] {size_kb:7.1f} KB")
    click.echo()


@backup.command()
@click.argument("path")
@click.argument("files", nargs=-1)
@click.option("--keep-existing", is_flag=True, help="Only add missing files, replace nothing.")
@click.option("--decrypt", is_flag=True, help="Decrypt the .enc files that are restored.")
@click.option("--encrypt", is_flag=True, help="Encrypt the files that are restored.")
@click.option("--dry-run", is_flag=True, help="Show what would be restored, and stop.")
@click.option("--yes", "-y", is_flag=True, help="Don't ask before replacing files.")
@click.option("--json-output", "--json", "as_json", is_flag=True,
              help="Output as JSON. Restores only with --yes.")
@click.pass_context
def restore(
    ctx: click.Context,
    path: str,
    files: tuple[str, ...],
    keep_existing: bool,
    decrypt: bool,
    encrypt: bool,
    dry_run: bool,
    yes: bool,
    as_json: bool,
) -> None:
    """Put the files of a backup back in the project.

    PATH is the archive, as shown by 'backup create' and 'backup list'.
    FILES are files or folders in it. Without them, everything is restored.

    Examples:

        controlplane backup restore docs/.backup/backup_20260101T120000.tar.gz

        controlplane backup restore docs/.backup/backup_20260101T120000.tar.gz docs/guides
    """
    from devops_control_plane.core.services.backup.ops import (
        import_backup,
        plan_restore,
        restore_backup,
    )

    def fail(message: str) -> None:
        if as_json:
            click.echo(json.dumps({"error": message}, indent=2))
        else:
            click.secho(f"❌ {message}", fg="red")
        sys.exit(1)

    if decrypt and encrypt:
        fail("Choose --decrypt or --encrypt, not both")
    if keep_existing and (decrypt or encrypt):
        fail("--keep-existing doesn't work with --decrypt or --encrypt")

    project_root = _resolve_project_root(ctx)
    plan = plan_restore(
        project_root, path, list(files),
        keep_existing=keep_existing, decrypt=decrypt, encrypt=encrypt,
    )
    if "error" in plan:
        fail(plan["error"])

    if as_json and (dry_run or not yes):
        click.echo(json.dumps({**plan, "restored": False}, indent=2))
        return

    if not as_json:
        click.secho(f"\n♻️  {path}", fg="cyan", bold=True)
        for title, names in (("New", plan["new"]), ("Replaced", plan["replaced"]),
                             ("Kept as they are", plan["kept"])):
            if names:
                click.secho(f"   {title}: {len(names)}", bold=True)
                for name in names:
                    click.echo(f"     • {name}")
        click.echo()
        if dry_run:
            click.echo("   Nothing was restored (dry run).\n")
            return
        if not plan["new"] and not plan["replaced"]:
            click.echo("   Nothing to restore.\n")
            return
        if plan["replaced"] and not yes and not click.confirm(
            f"   Replace {len(plan['replaced'])} file(s)? Their current contents will be lost.",
        ):
            click.echo("   Nothing was restored.")
            return

    if keep_existing:
        result = import_backup(project_root, path, paths=plan["selected"])
    else:
        result = restore_backup(
            project_root, path, paths=plan["selected"],
            decrypt_restored=decrypt, encrypt_restored=encrypt,
        )
    if "error" in result:
        fail(result["error"])

    failed = result.get("failed", [])
    if as_json:
        click.echo(json.dumps(result, indent=2))
    else:
        done = result.get("imported", result.get("restored", []))
        click.secho(f"✅ Restored {len(done)} file(s)", fg="green", bold=True)
        for item in failed:
            click.secho(f"   ❌ {item['path']}: {item['error']}", fg="red")
        click.echo()
    if failed:
        sys.exit(1)


@backup.command()
@click.argument("path")
@click.pass_context
def delete(ctx: click.Context, path: str) -> None:
    """Delete a backup archive."""
    from devops_control_plane.core.services.backup.ops import delete_backup

    project_root = _resolve_project_root(ctx)
    result = delete_backup(project_root, path)

    if "error" in result:
        click.secho(f"❌ {result['error']}", fg="red")
        sys.exit(1)

    click.secho(f"✅ Deleted: {result.get('deleted', '?')}", fg="green")


@backup.command()
@click.option("--json-output", "--json", "as_json", is_flag=True, help="Output as JSON.")
@click.pass_context
def folders(ctx: click.Context, as_json: bool) -> None:
    """List scannable project folders."""
    from devops_control_plane.core.services.backup.ops import list_folders

    project_root = _resolve_project_root(ctx)
    result = list_folders(project_root)

    if as_json:
        click.echo(json.dumps(result, indent=2))
        return

    if not result:
        click.secho("No scannable folders found.", fg="yellow")
        return

    click.secho(f"📁 Folders ({len(result)}):", fg="cyan", bold=True)
    for f in result:
        click.echo(f"   • {f['name']}")
    click.echo()
