"""
L0 Data — Remediation handler registries.

Three layers of failure handlers, evaluated bottom-up (most specific first):
  Layer 3: Recipe-declared (on_failure in TOOL_RECIPES) — not here
  Layer 2: Method-family handlers (METHOD_FAMILY_HANDLERS)
  Layer 1: Infrastructure handlers (INFRA_HANDLERS)
  Layer 0: Bootstrap handlers (BOOTSTRAP_HANDLERS)

Each handler detects a failure pattern and offers MULTIPLE remediation
options. Option availability (ready/locked/impossible) is computed at
runtime by domain/remediation_planning.py — not stored here.

See .agent/plans/tool_install/remediation-model.md for full design.
"""

from __future__ import annotations

from .bootstrap import BOOTSTRAP_HANDLERS
from .constants import VALID_AVAILABILITY, VALID_CATEGORIES, VALID_STRATEGIES
from .infra import INFRA_HANDLERS
from .lib_package_map import LIB_TO_PACKAGE_MAP
from .method_families import METHOD_FAMILY_HANDLERS

__all__ = [
    "BOOTSTRAP_HANDLERS",
    "INFRA_HANDLERS",
    "LIB_TO_PACKAGE_MAP",
    "METHOD_FAMILY_HANDLERS",
    "VALID_AVAILABILITY",
    "VALID_CATEGORIES",
    "VALID_STRATEGIES",
]
