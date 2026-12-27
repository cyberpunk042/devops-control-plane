"""Vault crypto — lock, unlock, status, export."""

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
@click.argument("file", type=click.Path(exists=True))
@click.option("--passphrase", "-p", prompt=True, hide_input=True, help="Export passphrase.")
@click.option("--json-output", "--json", "as_json", is_flag=True, help="Output as JSON.")
@click.pass_context
def export(ctx: click.Context, file: str, passphrase: str, as_json: bool) -> None:
    """Export a vault file as a portable JSON envelope."""
    from devops_control_plane.core.services.vault_io import export_vault_file

    secret_path = Path(file).resolve()

    try:
        result = export_vault_file(secret_path, passphrase)
        if as_json:
            click.echo(json.dumps(result, indent=2))
        else:
            click.secho(f"✅ Exported: {secret_path.name}", fg="green", bold=True)
            click.echo(f"   Format: {result.get('format', 'unknown')}")
            click.echo(f"   Entries: {len(result.get('entries', []))}")
    except Exception as e:
        click.secho(f"❌ Export failed: {e}", fg="red")
        sys.exit(1)
