"""
Events package — Event Sourcing system for the Solution Control Plane.

Every operation → immutable Event → EventStore → Projections → Timeline.
"""

from devops_control_plane.core.services.events.correlation import (
    clear_correlation,
    get_correlation,
    set_correlation,
)
from devops_control_plane.core.services.events.models import Event
from devops_control_plane.core.services.events.store import EventStore

__all__ = [
    "Event",
    "EventStore",
    "clear_correlation",
    "get_correlation",
    "set_correlation",
]
