"""Artifact builders package."""

from __future__ import annotations

from .base import ArtifactBuilder, ArtifactStageInfo  # noqa: F401
from .cargo import CargoBuilder
from .docker import DockerBuilder
from .dotnet import DotnetBuilder
from .gem import GemBuilder
from .go import GoBuilder
from .gradle import GradleBuilder
from .makefile import MakefileBuilder
from .maven import MavenBuilder
from .mix import MixBuilder
from .npm import NpmBuilder
from .pip_builder import PipBuilder
from .script import ScriptBuilder

_BUILDERS: dict[str, type[ArtifactBuilder]] = {
    # Core builders
    "makefile": MakefileBuilder,
    "pip": PipBuilder,
    "script": ScriptBuilder,
    "docker": DockerBuilder,
    # Stack-specific builders
    "npm": NpmBuilder,
    "cargo": CargoBuilder,
    "go": GoBuilder,
    "maven": MavenBuilder,
    "gradle": GradleBuilder,
    "dotnet": DotnetBuilder,
    "mix": MixBuilder,
    "gem": GemBuilder,
}


def list_builders() -> list[str]:
    """Names of the builders."""
    return list(_BUILDERS)


def get_builder(name: str) -> ArtifactBuilder | None:
    """Get an artifact builder by name.

    Every stack has a dedicated builder with proper validation,
    staging, and output verification.
    """
    cls = _BUILDERS.get(name)
    return cls() if cls else None
