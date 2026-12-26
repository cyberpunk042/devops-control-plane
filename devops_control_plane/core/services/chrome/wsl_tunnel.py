"""WSL↔Windows tunnel backends — re-export stub.

The implementation has moved to ``wsl_transport.tunnel_backends``.
This stub preserves backward compatibility for existing importers.
"""

from devops_control_plane.core.services.wsl_transport.tunnel_backends import (  # noqa: F401
    TUNNEL_METHODS,
    MirroredConfig,
    NetshTunnel,
    SocatTunnel,
    SshTunnel,
    WslTunnel,
    get_active_tunnel,
    start_tunnel,
    stop_tunnel,
)
