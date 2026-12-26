"""Pages — segment engine, build, preview, CI, discovery, install."""
from __future__ import annotations

from .engine import (  # noqa: F401
    add_segment,
    build_segment,
    build_segment_stream,
    deploy_to_ghpages,
    detect_best_builder,
    ensure_gitignore,
    generate_ci_workflow,
    get_build_status,
    get_pages_meta,
    get_segment,
    get_segments,
    init_pages_from_project,
    install_builder_events,
    install_builder_stream,
    list_builders_detail,
    list_feature_categories,
    list_previews,
    merge_segments,
    remove_segment,
    resolve_file_to_segments,
    set_pages_meta,
    start_preview,
    stop_preview,
    update_segment,
)
