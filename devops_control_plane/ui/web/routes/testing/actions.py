"""Testing actions — run tests, coverage, generate template."""

from __future__ import annotations

from flask import jsonify, request

from devops_control_plane.core.services.events.tracked import tracked
from devops_control_plane.core.services.testing import ops as testing_ops
from devops_control_plane.ui.web.helpers import is_in_project, project_root as _project_root

from . import testing_bp


@testing_bp.route("/testing/run", methods=["POST"])
@tracked("testing.ran")
def testing_run():  # type: ignore[no-untyped-def]
    """Run tests."""
    data = request.get_json(silent=True) or {}
    root = _project_root()
    file = data.get("file")
    # "-…" would be an option of the test runner
    if file and (not isinstance(file, str) or file.startswith("-") or not is_in_project(file)):
        return jsonify({"error": f"Not in the project: {file}"}), 400
    result = testing_ops.run_tests(
        root,
        verbose=data.get("verbose", False),
        file_path=file,
        keyword=data.get("keyword"),
    )
    if "error" in result:
        return jsonify(result), 400

    return jsonify(result)


@testing_bp.route("/testing/coverage", methods=["POST"])
@tracked("testing.coverage")
def testing_coverage():  # type: ignore[no-untyped-def]
    """Run tests with coverage."""
    root = _project_root()
    result = testing_ops.test_coverage(root)
    return jsonify(result)


@testing_bp.route("/testing/generate/template", methods=["POST"])
@tracked("testing.template.generated")
def testing_generate_template():  # type: ignore[no-untyped-def]
    """Generate test template."""
    data = request.get_json(silent=True) or {}
    module = data.get("module", "")
    if not module:
        return jsonify({"error": "Missing 'module' field"}), 400

    root = _project_root()
    result = testing_ops.generate_test_template(
        root, module,
        stack=data.get("stack", "python"),
    )
    if "error" in result:
        return jsonify(result), 400

    return jsonify(result)
