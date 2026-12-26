"""Docs service — coverage, link checking, changelog/README generation."""
from __future__ import annotations

from .ops import (  # noqa: F401
    check_links,
    docs_coverage,
    docs_status,
    generate_changelog,
    generate_readme,
)
