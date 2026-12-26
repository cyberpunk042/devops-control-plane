"""
Artifacts engine — target lifecycle management.

Manages artifact targets (CRUD) and orchestrates builds
for distributable program artifacts (CLI, packages, bundles).

This mirrors the pages engine pattern but for tool outputs
rather than static site content.
"""

from .engine import (  # noqa: F401
    add_target,
    build_target_stream,
    get_build_status,
    get_target,
    get_targets,
    remove_target,
    update_target,
)
