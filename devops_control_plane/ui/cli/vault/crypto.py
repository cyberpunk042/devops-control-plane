"""Vault crypto — lock, unlock, status, export, import."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import click

from . import vault


def _secret_path(file: str) -> Path:
    """The readable file, whether it or its .vault was given."""
    path = Path(file).resolve()
    return path.with_suffix("") if path.suffix == ".vault" else path


@vault.command()
@click.argument("file", type=click.Path(exists=True))
@click.option("--passphrase", "-p", prompt=True, hide_input=True, help="Encryption passphrase.")
@click.pass_context
def lock(ctx: click.Context, file: str, passphrase: str) -> None:
    """Encrypt a secret file (lock it into the vault)."""
    from devops_control_plane.core.services.vault import lock_vault

    secret_path = Path(file).resolve()

    try:
        lock_vault(secret_path, passphrase)
        click.secho(f"✅ Locked: {secret_path.name}", fg="green", bold=True)
        click.echo(f"   Vault file: {secret_path.name}.vault")
    except FileNotFoundError as e:
        click.secho(f"❌ {e}", fg="red")
        sys.exit(1)
    except Exception as e:
        click.secho(f"❌ Lock failed: {e}", fg="red")
        sys.exit(1)


@vault.command()
@click.argument("file", type=click.Path())
@click.option("--passphrase", "-p", prompt=True, hide_input=True, help="Decryption passphrase.")
@click.pass_context
def unlock(ctx: click.Context, file: str, passphrase: str) -> None:
    """Decrypt a vault file (unlock it back to plaintext).

    FILE is the secret file or its vault: .env and .env.vault are the same.
    """
    from devops_control_plane.core.services.vault import unlock_vault

    secret_path = _secret_path(file)

    try:
        unlock_vault(secret_path, passphrase)
        click.secho(f"✅ Unlocked: {secret_path.name}.vault", fg="green", bold=True)
        click.echo(f"   Plaintext: {secret_path.name}")
    except FileNotFoundError as e:
        click.secho(f"❌ {e}", fg="red")
        sys.exit(1)
    except ValueError as e:
        click.secho(f"❌ {e}", fg="red")
        sys.exit(1)
    except Exception as e:
        click.secho(f"❌ Unlock failed: {e}", fg="red")
        sys.exit(1)


@vault.command()
@click.argument("file", type=click.Path())
@click.pass_context
def status(ctx: click.Context, file: str) -> None:
    """Check vault status for a secret file."""
    from devops_control_plane.core.services.vault import vault_status

    secret_path = _secret_path(file)
    result = vault_status(secret_path)

    if result.get("empty"):
        icon, state = "❓", "missing"
    elif result["locked"]:
        icon, state = "🔒", "locked"
    else:
        icon, state = "🔓", "unlocked"

    click.secho(f"{icon} {secret_path.name}: {state}", bold=True)
    if result.get("vault_file"):
        click.echo(f"   Vault file: {result['vault_file']}")


@vault.command()
@click.argument("file", type=click.Path())
@click.option("--passphrase", "-p", help="Password of the copy, at least 8 characters.")
@click.option(
    "--output", "-o", type=click.Path(dir_okay=False),
    help="File to create. Default: FILE.export.json, next to FILE.",
)
@click.option("--json-output", "--json", "as_json", is_flag=True,
              help="Print the copy instead of saving it.")
@click.pass_context
def export(
    ctx: click.Context, file: str, passphrase: str | None, output: str | None, as_json: bool,
) -> None:
    """Save an encrypted copy of a secret file, with its own password.

    FILE stays as it is.
    """
    from devops_control_plane.core.services.vault_io import export_vault_file

    def fail(message: str) -> None:
        click.secho(f"❌ {message}", fg="red", err=True)
        sys.exit(1)

    secret_path = _secret_path(file)
    locked = secret_path.with_name(f"{secret_path.name}.vault")
    if locked.exists() and not secret_path.exists():
        fail(f"{secret_path.name} is locked. Unlock it first, or copy {locked.name}: "
             "it is already encrypted")

    target = Path(output) if output else secret_path.with_name(f"{secret_path.name}.export.json")
    if not as_json and target.exists():
        fail(f"{target.name} already exists. Choose another name with --output")

    if passphrase is None:
        # On stderr, to keep it out of a redirected --json
        passphrase = click.prompt(
            "Password for the copy", hide_input=True, confirmation_prompt=True, err=True,
        )

    try:
        envelope = json.dumps(export_vault_file(secret_path, passphrase), indent=2)
        if as_json:
            click.echo(envelope)
            return
        with target.open("x", encoding="utf-8") as f:
            f.write(envelope + "\n")
    except (ValueError, OSError) as e:
        fail(f"Export failed: {e}")

    click.secho(f"✅ Exported: {secret_path.name}", fg="green", bold=True)
    click.echo(f"   Saved as: {target}")


@vault.command("import")
@click.argument("file", type=click.Path(exists=True, dir_okay=False))
@click.option("--passphrase", "-p", help="Password chosen for the copy when it was exported.")
@click.option(
    "--output", "-o", type=click.Path(dir_okay=False),
    help="File to restore. Default: the original name, in the current folder.",
)
@click.option("--dry-run", is_flag=True, help="Check the copy and show the changes only.")
@click.option("--force", is_flag=True, help="Replace the file without asking.")
def import_(
    file: str, passphrase: str | None, output: str | None, dry_run: bool, force: bool,
) -> None:
    """Restore a secret file from a copy made with "vault export".

    A file that already exists is replaced as a whole, after confirmation.
    """
    from devops_control_plane.core.services.vault_io import import_vault_file

    def fail(message: str) -> None:
        click.secho(f"❌ {message}", fg="red", err=True)
        sys.exit(1)

    try:
        envelope = json.loads(Path(file).read_text(encoding="utf-8"))
        if not isinstance(envelope, dict) or "ciphertext" not in envelope:
            raise ValueError
    except (ValueError, OSError):
        fail(f'{Path(file).name} isn\'t a copy made with "vault export"')

    # The name comes from the copy: never let it choose another folder
    name = Path(str(envelope.get("original_name", ""))).name
    if not output and not name:
        fail("The copy doesn't have the name of its file. Choose one with --output")
    target = Path(output or name)
    locked = target.with_name(f"{target.name}.vault")
    if locked.exists() and not target.exists():
        fail(f"{target.name} is locked. Unlock it first, or choose another name with --output")

    if passphrase is None:
        passphrase = click.prompt("Password of the copy", hide_input=True, err=True)

    try:
        preview = import_vault_file(envelope, target, passphrase, dry_run=True)
        for change in preview["changes"]:
            if change["action"] != "unchanged":
                click.echo(f"   {change['action']:<8} {change['key']}")
        if dry_run:
            click.echo(f"Nothing written. The copy would be restored as: {target}")
            return
        if target.exists() and not force:
            click.confirm(f"{target} already exists. Replace it?", abort=True, err=True)
        import_vault_file(envelope, target, passphrase)
    except (ValueError, OSError) as e:
        fail(f"Import failed: {e}")

    click.secho(f"✅ Restored: {target}", fg="green", bold=True)
