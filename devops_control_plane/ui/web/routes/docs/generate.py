"""Docs generation — changelog, readme."""

from __future__ import annotations

from flask import jsonify, request

from devops_control_plane.core.services.docs_svc import ops as docs_ops
from devops_control_plane.core.services.events.tracked import tracked
from devops_control_plane.ui.web.helpers import project_root as _project_root

from . import docs_bp


@docs_bp.route("/docs/generate/changelog", methods=["POST"])
@tracked("changelog.generated")
def docs_generate_changelog():  # type: ignore[no-untyped-def]
    """Generate CHANGELOG.md from git history."""
    data = request.get_json(silent=True) or {}
    result = docs_ops.generate_changelog(
        _project_root(),
        max_commits=data.get("commits", 50),
        since=data.get("since"),
    )
    if "error" in result:
        return jsonify(result), 400
    return jsonify(result)


@docs_bp.route("/docs/generate/readme", methods=["POST"])
@tracked("docs.readme.generated")
def docs_generate_readme():  # type: ignore[no-untyped-def]
    """Generate README.md template.

    JSON body (optional):
        write: write the file, unless there is one (default false — returns its content)
    """
    from devops_control_plane.core.services.docker_ops import write_generated_file

    root = _project_root()
    result = docs_ops.generate_readme(root)
    if (request.get_json(silent=True) or {}).get("write") and "error" not in result:
        result = write_generated_file(root, result["file"])
    return jsonify(result), 400 if "error" in result else 200
