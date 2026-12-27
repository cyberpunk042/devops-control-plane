"""Adapters — tool bindings for external integrations.

Public re-exports for convenient access.
"""

from devops_control_plane.adapters.base import Adapter, ExecutionContext
from devops_control_plane.adapters.mock import MockAdapter
from devops_control_plane.adapters.registry import AdapterRegistry

__all__ = [
    "Adapter",
    "AdapterRegistry",
    "ExecutionContext",
    "MockAdapter",
]
