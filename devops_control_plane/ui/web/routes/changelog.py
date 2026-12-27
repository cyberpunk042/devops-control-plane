"""Changelog API routes — view, edit, manage entries, bootstrap, cut release.

Thin HTTP wrappers over ``devops_control_plane.core.services.changelog``.
"""

from __future__ import annotations

from flask import Blueprint, jsonify, request

from devops_control_plane.core.services.changelog import engine
from devops_control_plane.core.services.changelog.engine import ChangelogError
from devops_control_plane.core.services.events.tracked import tracked
from devops_control_plane.ui.web.helpers import project_root as _project_root

changelog_bp = Blueprint("changelog", __name__)


@changelog_bp.errorhandler(ChangelogError)
def _changelog_error(error: ChangelogError):  # type: ignore[no-untyped-def]
    return jsonify({"error": str(error)}), 400


# ═══════════════════════════════════════════════════════════════════
#  Read
# ═══════════════════════════════════════════════════════════════════


@changelog_bp.route("/changelog")
def changelog_get():  # type: ignore[no-untyped-def]
    """What CHANGELOG.md says.

    Response:
        {
            "ok": true,
            "exists": true,
            "unreleased": { groups: [{ label, key, items: [{ text, breaking }] }], entry_count, has_breaking },
            "releases": [ { version, date, groups, entry_count }, ... ],
            "headings": { "feat": "Added", ... },
            "suggested_version": "0.3.0",
            "suggested_bump": "minor"
        }
    """
    from devops_control_plane.core.services.changelog.models import ChangelogSection
    from devops_control_plane.core.services.changelog.release import suggest_version

    root = _project_root()
    changelog = engine.load_changelog(root)
    version, bump = suggest_version(root, changelog)
    unreleased = (changelog and changelog.unreleased) or ChangelogSection("Unreleased", 0, 0)

    return jsonify({
        "ok": True,
        "exists": changelog is not None,
        "unreleased": engine.section_as_dict(unreleased),
        "releases": [engine.section_as_dict(r) for r in changelog.releases] if changelog else [],
        "headings": engine.headings(changelog),
        "suggested_version": version,
        "suggested_bump": bump,
    })


# ═══════════════════════════════════════════════════════════════════
#  Entry management
# ═══════════════════════════════════════════════════════════════════


@changelog_bp.route("/changelog/entry", methods=["POST"])
@tracked("changelog.entry.added")
def changelog_add_entry():  # type: ignore[no-untyped-def]
    """Add an entry to [Unreleased].

    JSON body:
        section: type of the entry (e.g. "feat", "fix", "security")
        text: entry text
        breaking: optional bool (default false)
    """
    data = request.get_json(silent=True) or {}
    section = data.get("section", "").strip()
    if not section:
        return jsonify({"error": "Section key is required (e.g. 'feat', 'fix')"}), 400
    result = engine.add_entry(
        _project_root(), section, data.get("text", ""), breaking=bool(data.get("breaking")),
    )
    return jsonify({"ok": True, **result})


@changelog_bp.route("/changelog/entry", methods=["PUT"])
@tracked("changelog.entry.edited")
def changelog_edit_entry():  # type: ignore[no-untyped-def]
    """Edit an entry in [Unreleased].

    JSON body:
        old_text: current entry text (exact match)
        new_text: replacement text
    """
    data = request.get_json(silent=True) or {}
    engine.edit_entry(_project_root(), data.get("old_text", ""), data.get("new_text", ""))
    return jsonify({"ok": True})


@changelog_bp.route("/changelog/entry", methods=["DELETE"])
@tracked("changelog.entry.deleted")
def changelog_delete_entry():  # type: ignore[no-untyped-def]
    """Remove an entry from [Unreleased].

    JSON body:
        text: entry text to remove (exact match)
    """
    data = request.get_json(silent=True) or {}
    engine.remove_entry(_project_root(), data.get("text", ""))
    return jsonify({"ok": True})


# ═══════════════════════════════════════════════════════════════════
#  Bootstrap — write a first CHANGELOG.md from git history
# ═══════════════════════════════════════════════════════════════════


@changelog_bp.route("/changelog/bootstrap", methods=["POST"])
@tracked("changelog.generated")
def changelog_bootstrap():  # type: ignore[no-untyped-def]
    """Write a first CHANGELOG.md from git history. Never replaces one.

    JSON body (optional):
        max_commits: max commits to scan (default 200)
        save: whether to save immediately (default false — returns preview)
    """
    data = request.get_json(silent=True) or {}
    root = _project_root()
    text, commits = engine.changelog_from_git(root, max_commits=int(data.get("max_commits", 200)))
    save = bool(data.get("save"))
    if save:
        engine.create_changelog(root, text)
    return jsonify({"ok": True, "commits": commits, "preview": text, "saved": save})


# ═══════════════════════════════════════════════════════════════════
#  Cut release — move [Unreleased] → [x.y.z]
# ═══════════════════════════════════════════════════════════════════


@changelog_bp.route("/changelog/release", methods=["POST"])
@tracked("changelog.released")
def changelog_cut_release():  # type: ignore[no-untyped-def]
    """Cut a release: move [Unreleased] → [version], set the version, commit, tag.

    JSON body:
        version: version string (e.g. "0.2.0") — required
        date: optional release date (YYYY-MM-DD), defaults to today
        bump: write the version in the project's files (default true)
        commit: commit these files (default true)
        create_tag: create a git tag, needs the commit (default true)
    """
    from devops_control_plane.core.services.changelog.release import make_release, plan_release

    data = request.get_json(silent=True) or {}
    version = data.get("version", "").strip()
    if not version:
        return jsonify({"error": "Version is required"}), 400

    root = _project_root()
    result = make_release(root, plan_release(
        root, version,
        date=data.get("date", ""),
        bump=data.get("bump", True),
        commit=data.get("commit", True),
        tag=data.get("create_tag", True),
    ))
    return jsonify(result), 400 if "error" in result else 200
