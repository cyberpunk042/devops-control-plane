"""
Security operations — backward-compat re-export hub.

Constants and helpers live in ``security_common``.
Scanning lives in ``security_scan``.
Posture scoring lives in ``security_posture``.
"""

from __future__ import annotations

# ── Common ──
from .common import (  # noqa: F401
    _EXPECTED_SECRET_FILES,
    _NOSEC_RE,
    _NOSEC_STRIP_RE,
    _SECRET_PATTERNS,
    _SKIP_DIRS,
    _SKIP_EXTENSIONS,
    _has_nosec,
    _should_scan,
    batch_dismiss_findings,
    dismiss_finding,
    undismiss_finding,
    undismiss_finding_audited,
)

# ── Posture ──
from .posture import (  # noqa: F401
    security_posture,
)

# ── Scanning ──
from .scan import (  # noqa: F401
    _is_gitignored,
    _iter_files,
    _sensitive_patterns,
    detect_sensitive_files,
    generate_gitignore,
    gitignore_analysis,
    scan_secrets,
)
