"""
Page builders — pluggable static site generators.

Registry of all available builders. Import this module to get
access to the builder registry.
"""

from __future__ import annotations

from devops_control_plane.core.services.pages_builders.base import (
    BuilderInfo,
    BuildResult,
    ConfigField,
    LogStream,
    PageBuilder,
    PipelineResult,
    SegmentConfig,
    StageInfo,
    StageResult,
    run_pipeline,
)
from devops_control_plane.core.services.pages_builders.custom import CustomBuilder
from devops_control_plane.core.services.pages_builders.docusaurus import DocusaurusBuilder
from devops_control_plane.core.services.pages_builders.hugo import HugoBuilder
from devops_control_plane.core.services.pages_builders.mkdocs import MkDocsBuilder
from devops_control_plane.core.services.pages_builders.raw import RawBuilder
from devops_control_plane.core.services.pages_builders.sphinx import SphinxBuilder

# ── Builder registry ────────────────────────────────────────────────

_BUILDERS: dict[str, PageBuilder] = {}


def _register_defaults() -> None:
    """Register all built-in builders."""
    for cls in (RawBuilder, MkDocsBuilder, HugoBuilder, DocusaurusBuilder, SphinxBuilder, CustomBuilder):
        builder = cls()
        _BUILDERS[builder.info().name] = builder


def get_builder(name: str) -> PageBuilder | None:
    """Get a builder by name."""
    if not _BUILDERS:
        _register_defaults()
    return _BUILDERS.get(name)


def list_builders() -> list[BuilderInfo]:
    """List all builders with availability status."""
    if not _BUILDERS:
        _register_defaults()

    result = []
    for builder in _BUILDERS.values():
        info = builder.info()
        info.available = builder.detect()
        result.append(info)
    return result


__all__ = [
    "BuildResult",
    "BuilderInfo",
    "ConfigField",
    "LogStream",
    "PageBuilder",
    "PipelineResult",
    "SegmentConfig",
    "StageInfo",
    "StageResult",
    "get_builder",
    "list_builders",
    "run_pipeline",
]
