"""
Git-native ledger — audit snapshots stored in git.

Public API::

    from devops_control_plane.core.services.ledger import save_audit_snapshot, list_saved_audits

Storage:
    - Audit snapshots are stored on the ``ledger`` orphan branch via a
      dedicated ``.ledger/`` worktree (gitignored, never touches main).
    - Audit metadata is also stored as annotated tags at
      ``refs/tags/scp/audit/<snapshot_id>``.

Runs are ephemeral and stored locally in ``.state/runs.jsonl``.
See ``run_tracker.py`` for run storage.
"""

from devops_control_plane.core.services.ledger.ledger_ops import (
    delete_saved_audit,
    ensure_ledger,
    get_saved_audit,
    list_saved_audits,
    pull_ledger,
    push_ledger,
    save_audit_snapshot,
)

__all__ = [
    "delete_saved_audit",
    "ensure_ledger",
    "get_saved_audit",
    "list_saved_audits",
    "pull_ledger",
    "push_ledger",
    "save_audit_snapshot",
]
