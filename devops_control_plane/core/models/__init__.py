"""
Domain models — Pydantic types for the control plane.

All models are re-exported here for convenient access:

    from devops_control_plane.core.models import Project, Module, Stack, Action, Receipt, ProjectState
"""

from devops_control_plane.core.models.action import Action, Receipt
from devops_control_plane.core.models.module import Module, ModuleHealth
from devops_control_plane.core.models.project import Environment, ExternalLinks, ModuleRef, Project
from devops_control_plane.core.models.stack import (
    AdapterRequirement,
    DetectionRule,
    Stack,
    StackCapability,
)
from devops_control_plane.core.models.state import (
    AdapterState,
    ModuleState,
    OperationRecord,
    ProjectState,
)

__all__ = [
    # action.py
    "Action",
    "AdapterRequirement",
    "AdapterState",
    "DetectionRule",
    "Environment",
    "ExternalLinks",
    # module.py
    "Module",
    "ModuleHealth",
    "ModuleRef",
    "ModuleState",
    "OperationRecord",
    # project.py
    "Project",
    # state.py
    "ProjectState",
    "Receipt",
    # stack.py
    "Stack",
    "StackCapability",
]
