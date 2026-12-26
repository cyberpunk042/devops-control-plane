"""
L0 Data — Specialized tool recipes (devtools, media, docs, config, build tools, browser).
"""

from __future__ import annotations

from devops_control_plane.core.services.tool_install.data.recipes.specialized.browser import (
    _BROWSER_RECIPES,
)
from devops_control_plane.core.services.tool_install.data.recipes.specialized.build_tools import (
    _BUILD_TOOLS_RECIPES,
)
from devops_control_plane.core.services.tool_install.data.recipes.specialized.config import (
    _CONFIG_RECIPES,
)
from devops_control_plane.core.services.tool_install.data.recipes.specialized.devtools import (
    _DEVTOOLS_RECIPES,
)
from devops_control_plane.core.services.tool_install.data.recipes.specialized.media_docs import (
    _MEDIA_DOCS_RECIPES,
)

_SPECIALIZED_RECIPES: dict[str, dict] = {
    **_BROWSER_RECIPES,
    **_DEVTOOLS_RECIPES,
    **_MEDIA_DOCS_RECIPES,
    **_CONFIG_RECIPES,
    **_BUILD_TOOLS_RECIPES,
}
