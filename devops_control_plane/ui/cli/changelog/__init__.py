"""
CLI commands for the changelog and releases.

Thin wrappers over ``devops_control_plane.core.services.changelog``.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import NoReturn

import click

TYPES = (
    "feat", "fix", "changed", "deprecated", "removed", "security",
    "docs", "perf", "refactor", "style", "test", "build", "ci", "chore",
)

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


@click.group()
def changelog() -> None:
    """Changelog — what changed in each version, and releases."""


@changelog.command()
@click.argument("version", default="unreleased")
@click.option("--all", "everything", is_flag=True, help="List all versions.")
@_json_option
@click.pass_context
def show(ctx: click.Context, version: str, everything: bool, as_json: bool) -> None:
    """Show what isn't released yet, or what VERSION changed."""
    from devops_control_plane.core.services.changelog.engine import (
        ChangelogError,
        load_changelog,
        section_as_dict,
    )
    from devops_control_plane.core.services.changelog.release import suggest_version

    root = _resolve_project_root(ctx)
    try:
        document = load_changelog(root)
    except ChangelogError as e:
        _fail(str(e), as_json)
    if document is None:
        _fail("There is no CHANGELOG.md. Write a first one with: controlplane changelog init", as_json)

    if everything:
        if as_json:
            click.echo(json.dumps([section_as_dict(s) for s in document.sections], indent=2, ensure_ascii=False))
            return
        for listed in document.sections:
            count = len(listed.entries)
            click.echo(f"   {listed.version:<16} {listed.date:<12} "
                       f"{count} {'entry' if count == 1 else 'entries'}")
        return

    section = document.section(version)
    if section is None and version != "unreleased":
        names = ", ".join(s.version for s in document.releases[:8]) or "none"
        _fail(f"No version {version}. The latest: {names}", as_json)
    if as_json:
        click.echo(json.dumps(section_as_dict(section) if section else {}, indent=2, ensure_ascii=False))
        return
    if section is None or not section.entries:
        click.echo("   Nothing in [Unreleased] yet")
        return
    click.secho(f"📋 {section.version}{f'  ({section.date})' if section.date else ''}", fg="cyan", bold=True)
    click.echo(document.body(section))
    if section.is_unreleased:
        next_version, reason = suggest_version(root, document)
        click.echo()
        click.secho(f"   Next version: {next_version} ({reason})", fg="yellow")


@changelog.command()
@click.argument("text")
@click.option("--type", "-t", "entry_type", type=click.Choice(TYPES), default="feat", show_default=True,
              help="What kind of change it is.")
@click.option("--breaking", is_flag=True, help="People have to change something on their side.")
@click.pass_context
def add(ctx: click.Context, text: str, entry_type: str, breaking: bool) -> None:
    """Add an entry to what isn't released yet.

    It goes under the heading that the file uses, for example "Fixed" or
    "Bug Fixes":

        controlplane changelog add "Invoices show the right total" -t fix
    """
    from devops_control_plane.core.services.changelog.engine import ChangelogError, add_entry

    try:
        result = add_entry(_resolve_project_root(ctx), entry_type, text, breaking=breaking)
    except (ChangelogError, OSError) as e:
        _fail(str(e))
    if result["added"]:
        click.secho(f"✅ Added under {result['heading']}", fg="green")
    else:
        click.echo("   Already there")


@changelog.command()
@click.argument("text")
@click.pass_context
def remove(ctx: click.Context, text: str) -> None:
    """Remove an entry that isn't released yet. A part of its TEXT is enough."""
    from devops_control_plane.core.services.changelog.engine import (
        ChangelogError,
        load_changelog,
        remove_entry,
    )

    root = _resolve_project_root(ctx)
    try:
        document = load_changelog(root)
        section = document.unreleased if document else None
        texts = [entry.text for entry in section.entries] if section else []
        found = [t for t in texts if t == text] or [t for t in texts if text.lower() in t.lower()]
        if not found:
            _fail(f"No entry in [Unreleased] with: {text}")
        if len(found) > 1:
            _fail("Several entries have this text. Say more of it:\n" + "\n".join(f"   - {t}" for t in found))
        remove_entry(root, found[0])
    except (ChangelogError, OSError) as e:
        _fail(str(e))
    click.secho(f"✅ Removed: {found[0]}", fg="green")


@changelog.command()
@click.option("--commits", default=200, show_default=True, help="How many commits to read.")
@click.option("--dry-run", is_flag=True, help="Show it, and write nothing.")
@click.pass_context
def init(ctx: click.Context, commits: int, dry_run: bool) -> None:
    """Write a first CHANGELOG.md from the git history.

    There is a section for each version tag. An existing file is never replaced.
    """
    from devops_control_plane.core.services.changelog.engine import (
        ChangelogError,
        changelog_from_git,
        create_changelog,
    )

    try:
        text, count = changelog_from_git(_resolve_project_root(ctx), max_commits=commits)
        if dry_run:
            click.echo(text)
            return
        create_changelog(_resolve_project_root(ctx), text)
    except (ChangelogError, OSError) as e:
        _fail(str(e))
    click.secho(f"✅ CHANGELOG.md written from {count} commits", fg="green")
    click.echo("   Read it, and keep what matters to the people who use the project")


@changelog.command()
@click.argument("version", default="")
@click.option("--date", default="", help="Date of the release, as YYYY-MM-DD (default: today).")
@click.option("--no-bump", is_flag=True, help="Leave the version in the project's files.")
@click.option("--no-commit", is_flag=True, help="Only change the files: no commit and no tag.")
@click.option("--no-tag", is_flag=True, help="Don't create the tag.")
@click.option("--dry-run", is_flag=True, help="Show what would change, and change nothing.")
@click.option("--yes", "-y", is_flag=True, help="Don't ask.")
@click.pass_context
def release(
    ctx: click.Context, version: str, date: str, no_bump: bool, no_commit: bool, no_tag: bool,
    dry_run: bool, yes: bool,
) -> None:
    """Turn what isn't released yet into VERSION.

    Dates the version in CHANGELOG.md, writes it in pyproject.toml, package.json
    and Cargo.toml, commits these files, and creates the tag. Nothing is pushed.
    Without VERSION, suggests the next one from the entries.
    """
    from difflib import unified_diff

    from devops_control_plane.core.services.changelog.engine import ChangelogError
    from devops_control_plane.core.services.changelog.release import make_release, plan_release
    from devops_control_plane.core.services.text_file import read_text

    root = _resolve_project_root(ctx)
    try:
        plan = plan_release(
            root, version, date=date, bump=not no_bump, commit=not no_commit,
            tag=not (no_tag or no_commit),
        )
        before = {path: read_text(root / path) for path in plan.files}
    except (ChangelogError, OSError) as e:
        _fail(str(e))

    was = f"  (now {plan.current})" if plan.current else ""
    click.secho(f"🏷️  Release {plan.version}{was}", fg="cyan", bold=True)
    for path in plan.files:
        click.echo(f"   {path}")
    if plan.commit:
        click.echo(f"   Commits these files{f', and creates the tag {plan.tag}' if plan.create_tag else ''}")
    if dry_run:
        for path, text in plan.files.items():
            click.echo()
            click.echo("".join(unified_diff(
                before[path].splitlines(keepends=True), text.splitlines(keepends=True), path, path, n=1,
            )).rstrip())
        return
    if not yes:
        click.confirm("   Release?", abort=True)

    result = make_release(root, plan)
    if "error" in result:
        _fail(result["error"])
    if result["commit"]:
        click.secho(f"✅ {plan.version} released in {result['commit']}", fg="green")
    else:
        click.secho(f"✅ {plan.version} written", fg="green")
    if result.get("tag_error"):
        _fail(f"The tag was not created: {result['tag_error']}")
    if result["commit"]:
        click.echo("   Send it when you're ready:")
        click.echo("   git push")
        if result["tag"]:
            click.echo(f"   git push origin {result['tag']}")
