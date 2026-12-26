"""
Event enrichment — derives semantic types, summaries, and deltas.

Transforms raw mediator computation data into rich timeline events.
Reuses _extract_summary() and _extract_detail() from devops/activity.py.
"""

from __future__ import annotations

import logging
from typing import Any

from devops_control_plane.core.services.mediator.subscribers.activity import (
    _path_to_card_key,
)

logger = logging.getLogger(__name__)


# Single source of truth for path→card_key is in activity.py.


def _index_delta_counts(delta: Any) -> tuple[int, int, int]:
    """Number of (added, removed, modified) files in an ``index.delta`` value.

    That is a ``ScanDelta`` when just computed, a dict when read from disk.
    """
    if isinstance(delta, dict):
        parts = [delta.get(key) for key in ("added", "removed", "modified")]
    else:
        parts = [getattr(delta, key, None) for key in ("added", "removed", "modified")]
    added, removed, modified = (len(part or ()) for part in parts)
    return added, removed, modified


def _to_dict(data: Any) -> dict:
    """Convert dataclass, object, or dict to a plain dict. Returns {} on failure."""
    if isinstance(data, dict):
        return data
    if hasattr(data, "__dataclass_fields__"):
        try:
            return {k: getattr(data, k, None) for k in data.__dataclass_fields__}
        except Exception:
            pass
    if hasattr(data, "__dict__"):
        return {k: v for k, v in data.__dict__.items() if not k.startswith("_")}
    return {}


# ── Semantic event type derivation ───────────────────────────────────

_ACTION_MAP = {
    # Index
    "index.scan": "index.scanned",
    "index.delta": "index.delta.computed",
    "index.files": "index.files.mapped",
    "index.dirs": "index.dirs.mapped",
    "index.paths": "index.paths.mapped",
    "index.classify": "index.classified",
    "index.symbols": "index.symbols.indexed",
    "index.stats": "index.stats.computed",
    "index.view": "index.view.built",
    "index.peek": "index.peek.cached",
    # DevOps
    "devops.docker": "docker.scanned",
    "devops.k8s": "k8s.scanned",
    "devops.terraform": "terraform.scanned",
    "devops.git": "git.status.scanned",
    "devops.github": "github.status.scanned",
    "devops.ci": "ci.scanned",
    "devops.env": "env.scanned",
    "devops.security": "security.scanned",
    "devops.packages": "packages.scanned",
    "devops.quality": "quality.scanned",
    "devops.testing": "testing.scanned",
    "devops.docs": "docs.scanned",
    "devops.dns": "dns.scanned",
    "devops.status": "project.status.computed",
    # Audit
    "audit.scores": "audit.scores.computed",
    "audit.system": "audit.system.scanned",
    "audit.deps": "audit.deps.scanned",
    "audit.structure": "audit.structure.scanned",
    "audit.clients": "audit.clients.scanned",
    "audit.system_deep": "audit.system.deep_scanned",
    "audit.l2_structure": "audit.l2.structure.analyzed",
    "audit.l2_quality": "audit.l2.quality.analyzed",
    "audit.l2_repo": "audit.l2.repo.analyzed",
    "audit.l2_risks": "audit.l2.risks.analyzed",
    "audit.scores_enriched": "audit.scores.enriched",
    # Posture
    "posture.full": "posture.assessed",
    "posture.summary": "posture.scored",
    "posture.platform": "posture.platform.scanned",
    "posture.project": "posture.project.assessed",
    "posture.toolchain": "posture.toolchain.scanned",
    "posture.runtime": "posture.runtime.checked",
    # GitHub
    "github.pulls": "github.pulls.fetched",
    "github.runs": "github.runs.fetched",
    "github.workflows": "github.workflows.fetched",
    # Catalog
    "catalog.tools": "catalog.tools.scanned",
    "catalog.builders": "catalog.builders.scanned",
    "catalog.scripts": "catalog.scripts.scanned",
    "catalog.pages": "pages.scanned",
}


def derive_event_type(path: str) -> str:
    """Derive semantic event type from a mediator path."""
    if path in _ACTION_MAP:
        return _ACTION_MAP[path]
    # Fallback: domain.suffix.computed
    if "." in path:
        return f"{path}.computed"
    return f"{path}.computed"


# ── Summary extraction ───────────────────────────────────────────────

def extract_summary(path: str, data: Any) -> str:
    """Extract a human-readable summary from resolver result.

    Reuses _extract_summary from devops/activity.py which already
    handles every card key with rich formatting.
    """
    if not isinstance(data, dict):
        if isinstance(data, list):
            return f"{path.split('.')[-1]}: {len(data)} entries"
        data = _to_dict(data)
        if not data:
            return path.split(".")[-1]

    # Posture nodes: summarize what was found
    if path.startswith("posture."):
        if data.get("summary"):
            summary: str = data["summary"]
            return summary
        items = data.get("items", [])
        if items:
            ok = [i for i in items if isinstance(i, dict) and i.get("rank") in ("current", "ok")]
            warn = [i for i in items if isinstance(i, dict) and i.get("rank") not in ("current", "ok", "")]
            parts = []
            if ok:
                parts.append(f"{len(ok)} ok")
            if warn:
                names = ", ".join(i.get("name", "?") for i in warn[:3])
                parts.append(f"{len(warn)} warning(s): {names}")
            if parts:
                return " · ".join(parts)
        rank = data.get("rank") or data.get("overall_rank")
        if rank:
            return f"{path.split('.')[-1]}: {rank}"

    # Index nodes: descriptive summaries
    if path == "index.scan":
        if isinstance(data, dict):
            return f"{len(data)} files scanned"
        return "filesystem scanned"
    if path == "index.delta":
        added, removed, modified = _index_delta_counts(data)
        if added or removed or modified:
            return f"{added} added, {removed} removed, {modified} modified"
        return "no file changes"
    if path == "index.files":
        count = len(data) if isinstance(data, dict) else 0
        return f"{count} filename mappings"
    if path == "index.dirs":
        count = len(data) if isinstance(data, dict) else 0
        return f"{count} directory mappings"
    if path == "index.paths":
        count = len(data) if isinstance(data, (dict, set, list)) else 0
        return f"{count} paths indexed"
    if path == "index.classify":
        if isinstance(data, dict):
            lang = data.get("primary_language", "?")
            fws = data.get("frameworks", [])
            return f"Language: {lang}, {len(fws)} framework(s)"
        return "classified"
    if path == "index.symbols":
        count = len(data) if isinstance(data, dict) else 0
        return f"{count} symbols indexed"
    if path == "index.stats":
        if isinstance(data, dict):
            files = data.get("file_count", "?")
            symbols = data.get("symbol_count", "?")
            lang = data.get("primary_language", "?")
            return f"{files} files, {symbols} symbols, {lang}"
        return "stats computed"
    if path == "index.view":
        if isinstance(data, dict):
            count = len(data)
            return f"View cache rebuilt ({count} entries)"
        return "View cache rebuilt"
    if path == "index.peek":
        if isinstance(data, dict):
            count = len(data)
            return f"Peek cache rebuilt ({count} entries)"
        return "Peek cache rebuilt"

    # Catalog
    if path == "catalog.tools" and isinstance(data, dict):
        avail = data.get("available", 0)
        missing = data.get("missing_count", 0)
        return f"{avail} tools available, {missing} missing"
    if path == "catalog.builders" and isinstance(data, dict):
        builders = data.get("builders", [])
        builder_names = [b.get("name", "?") for b in builders if isinstance(b, dict) and b.get("available")]
        if builder_names:
            return f"Builders: {len(builder_names)} available — {', '.join(builder_names[:5])}"
        return f"Builders: {len(builders)} detected, none available"
    if path == "catalog.scripts" and isinstance(data, dict):
        scripts = data.get("scripts", [])
        script_names = [str(s.get("name", s.get("id", "?"))) for s in scripts if isinstance(s, dict)]
        if script_names:
            return f"Scripts: {len(script_names)} found — {', '.join(script_names[:5])}"
        total = data.get("total", len(scripts))
        return f"Scripts: {total} found"
    if path == "catalog.pages" and isinstance(data, dict):
        pages = data.get("pages", [])
        if isinstance(pages, list):
            return f"Pages: {len(pages)} configured"
        return "Pages scanned"

    # Audit system: fix raw dict leaking
    if path == "audit.system" and isinstance(data, dict):
        os_info = data.get("os", {})
        if isinstance(os_info, dict):
            name = os_info.get("name", os_info.get("system", "?"))
        else:
            name = str(os_info)[:30]
        tools = data.get("tools", [])
        avail = sum(1 for t in tools if isinstance(t, dict) and t.get("available"))
        return f"System: {name} · {avail}/{len(tools)} tools"
    if path == "audit.system_deep" and isinstance(data, dict):
        tier = data.get("deep_tier", "?")
        results = data.get("results", {})
        count = len(results) if isinstance(results, dict) else 0
        return f"Deep system scan (tier {tier}, {count} checks)"

    # Fallback: try activity.py's _extract_summary (covers devops cards)
    try:
        from devops_control_plane.core.services.devops.activity import _extract_summary
        card_key = _path_to_card_key(path)
        result = _extract_summary(card_key, data)
        if result and result != "completed" and not result.endswith(" total"):
            return result
    except Exception:
        pass

    # Fallback: try common fields
    for key in ("summary", "label", "message"):
        val = data.get(key)
        if isinstance(val, str) and val:
            return val[:120]

    # Descriptive fallback from data shape
    suffix = path.split(".")[-1].replace("_", " ")
    if isinstance(data, dict):
        # Try to show the most useful count
        for count_key in ("total", "count", "items", "entries"):
            val = data.get(count_key)
            if isinstance(val, (int, float)):
                return f"{suffix.title()}: {int(val)} items"
            elif isinstance(val, list):
                return f"{suffix.title()}: {len(val)} items"
    return suffix.title()


# ── Result summary extraction ────────────────────────────────────────

def extract_result_summary(path: str, data: Any) -> dict:
    """Extract key metrics from resolver result as a compact dict.

    Returns the MOST USEFUL information for the timeline entry detail.
    """
    if isinstance(data, list):
        return {"count": len(data)}
    data = _to_dict(data)
    if not data:
        return {}

    # ── Path-specific extractors ─────────────────────────────────

    # Posture nodes: show each item's name, value, and detail
    if path.startswith("posture."):
        d: dict[str, Any] = {}
        items = data.get("items", [])
        for item in items:
            if isinstance(item, dict):
                name = item.get("name", "?")
                value = item.get("value", "")
                detail = item.get("detail", "")
                rank = item.get("rank", "")
                entry = str(value)
                if detail and detail != value:
                    entry += f" — {detail}"
                if rank and rank not in ("current", "ok", ""):
                    entry += f" ({rank})"
                d[name] = entry
        if "overall_rank" in data:
            d["overall"] = f"{data['overall_rank']} — {data.get('summary', '')}"
        return d

    # Docker: version, containers, services, compose
    if path == "devops.docker":
        d = {}
        if data.get("available"):
            d["docker"] = "available"
            v = data.get("version", "")
            if "version" in v.lower():
                d["version"] = v.split(",")[0].replace("Docker version ", "")
        d["daemon"] = "running" if data.get("daemon_running") else "stopped"
        if data.get("compose_available"):
            d["compose"] = data.get("compose_version", "available")
        dfs = data.get("dockerfiles", [])
        if dfs:
            d["dockerfiles"] = len(dfs)
        svcs = data.get("compose_services", [])
        if svcs:
            d["services"] = ", ".join(s.get("name", s) if isinstance(s, dict) else str(s) for s in svcs[:5])
        return d

    # Security: findings with severity
    if path == "devops.security":
        findings = data.get("findings", [])
        posture = data.get("posture", {})
        d = {"findings": len(findings)}
        if posture:
            d["score"] = posture.get("score", "?")
            d["grade"] = posture.get("grade", "?")
        by_sev: dict[str, int] = {}
        for f in findings:
            s = f.get("severity", "info")
            by_sev[s] = by_sev.get(s, 0) + 1
        if by_sev:
            d["by_severity"] = ", ".join(f"{v} {k}" for k, v in sorted(by_sev.items()))
        return d

    # Git: branch, dirty, changes
    if path == "devops.git":
        return {
            "branch": data.get("branch", "?"),
            "commit": data.get("commit", "?")[:8],
            "dirty": data.get("dirty", False),
            "changes": data.get("total_changes", 0),
            "staged": data.get("staged_count", 0),
            "modified": data.get("modified_count", 0),
        }

    # CI: providers, workflows
    if path == "devops.ci":
        providers = data.get("providers", [])
        names = [p.get("name", "?") for p in providers if isinstance(p, dict)]
        return {
            "workflows": data.get("total_workflows", 0),
            "providers": ", ".join(names) if names else "none",
        }

    # Env: environments, active, vault state
    if path == "devops.env":
        envs = data.get("environments", [])
        active = next((e for e in envs if isinstance(e, dict) and e.get("active")), None)
        d = {"environments": len(envs)}
        if active:
            d["active"] = active.get("name", "?")
            d["vault"] = active.get("vault_state", "?")
            d["keys"] = active.get("local_keys", 0)
        return d

    # Packages
    if path == "devops.packages":
        managers = data.get("managers", [])
        names = [m.get("name", "?") for m in managers if isinstance(m, dict)]
        return {
            "managers": ", ".join(names) if names else "none",
            "total_installed": data.get("total_installed", 0),
        }

    # Catalog tools
    if path == "catalog.tools":
        return {
            "total": data.get("total", 0),
            "available": data.get("available", 0),
            "missing": data.get("missing_count", 0),
        }

    # Catalog builders
    if path == "catalog.builders":
        builders = data.get("builders", [])
        names = [b.get("name", "?") for b in builders if isinstance(b, dict)]
        avail = [b.get("name", "?") for b in builders if isinstance(b, dict) and b.get("available")]
        return {
            "total": len(builders),
            "available": ", ".join(avail) if avail else "none",
        }

    # Catalog scripts
    if path == "catalog.scripts":
        scripts = data.get("scripts", [])
        names = [s.get("name", s.get("id", "?")) for s in scripts if isinstance(s, dict)]
        return {
            "total": len(names),
            "scripts": ", ".join(names[:6]) if names else "none",
        }

    # Catalog pages
    if path == "catalog.pages":
        pages = data.get("pages", [])
        return {"total": len(pages) if isinstance(pages, list) else 0}

    # Index nodes
    if path == "index.scan":
        return {"files": len(data) if isinstance(data, dict) else 0}
    if path == "index.files":
        return {"mappings": len(data) if isinstance(data, dict) else 0}
    if path == "index.dirs":
        return {"directories": len(data) if isinstance(data, dict) else 0}
    if path == "index.paths":
        return {"paths": len(data) if isinstance(data, (dict, list, set)) else 0}
    if path == "index.classify":
        return {
            "language": data.get("primary_language", "?"),
            "frameworks": len(data.get("frameworks", [])),
        }
    if path == "index.symbols":
        return {"symbols": len(data) if isinstance(data, dict) else 0}
    if path == "index.view":
        return {"entries": len(data) if isinstance(data, dict) else 0}
    if path == "index.peek":
        return {"entries": len(data) if isinstance(data, dict) else 0}

    # Audit deep system
    if path == "audit.system_deep":
        return {
            "tier": data.get("deep_tier", "?"),
            "checks": len(data.get("results", {})),
            "project_root": data.get("project_root", "?"),
        }

    # Audit L2 repo
    if path == "audit.l2_repo":
        return {
            "repo_score": data.get("repo_score", "?"),
            "history_depth": data.get("history_depth", {}).get("score", "?") if isinstance(data.get("history_depth"), dict) else "?",
        }

    # Audit clients
    if path == "audit.clients":
        clients = data.get("clients", [])
        return {
            "total": len(clients) if isinstance(clients, list) else data.get("total", 0),
        }

    # GitHub runs
    if path == "github.runs":
        runs = data.get("runs", [])
        if runs:
            latest = runs[0]
            return {
                "total_runs": len(runs),
                "latest": latest.get("name", "?"),
                "conclusion": latest.get("conclusion", "?"),
                "branch": latest.get("headBranch", "?"),
            }
        return {"total_runs": 0}

    # GitHub pulls
    if path == "github.pulls":
        pulls = data.get("pulls", [])
        return {"open_prs": len(pulls)}

    # ── Fallback: use activity.py extractor then generic ─────────
    try:
        from devops_control_plane.core.services.devops.activity import _extract_detail
        card_key = _path_to_card_key(path)
        detail = _extract_detail(card_key, data)
        if detail:
            return detail
    except Exception:
        pass

    result = {}
    for key in ("total", "count", "findings", "score", "rank", "status"):
        if key in data:
            val = data[key]
            if isinstance(val, (int, float, str, bool)):
                result[key] = val
            elif isinstance(val, list):
                result[f"{key}_count"] = len(val)
    return result


# ── Delta detection ──────────────────────────────────────────────────

def compute_delta(path: str, new_data: Any, old_entry: Any) -> dict | None:
    """Compare old cached result vs new result. Returns delta or None.

    old_entry is a CacheEntry object with .data attribute, or None.
    """
    if old_entry is None:
        return {"status": "new"}  # first computation

    old_data = old_entry.data if hasattr(old_entry, "data") else old_entry

    # Index delta — the node already holds the change since the last scan
    if path == "index.delta":
        added, removed, modified = _index_delta_counts(new_data)
        if added or removed or modified:
            return {"added": added, "removed": removed, "modified": modified}
        return None

    if not isinstance(new_data, dict) or not isinstance(old_data, dict):
        return None

    delta = {}

    # Audit scores — compare scores
    if path in ("audit.scores", "audit.scores_enriched"):
        old_cx = old_data.get("complexity", {}).get("score")
        new_cx = new_data.get("complexity", {}).get("score")
        old_qu = old_data.get("quality", {}).get("score")
        new_qu = new_data.get("quality", {}).get("score")
        if old_cx is not None and new_cx is not None and old_cx != new_cx:
            delta["complexity"] = {"was": old_cx, "now": new_cx, "delta": round(new_cx - old_cx, 2)}
        if old_qu is not None and new_qu is not None and old_qu != new_qu:
            delta["quality"] = {"was": old_qu, "now": new_qu, "delta": round(new_qu - old_qu, 2)}
        return delta or None

    # Security — compare finding count
    if path == "devops.security":
        old_count = old_data.get("finding_count", len(old_data.get("findings", [])))
        new_count = new_data.get("finding_count", len(new_data.get("findings", [])))
        if old_count != new_count:
            return {"findings": {"was": old_count, "now": new_count, "delta": new_count - old_count}}
        return None

    # Docker — compare container/image count
    if path == "devops.docker":
        for key in ("dockerfiles", "compose_services"):
            old_val = old_data.get(key, [])
            new_val = new_data.get(key, [])
            if (
                isinstance(old_val, list)
                and isinstance(new_val, list)
                and len(old_val) != len(new_val)
            ):
                delta[key] = {"was": len(old_val), "now": len(new_val)}
        return delta or None

    # Catalog tools — compare available/missing
    if path == "catalog.tools":
        old_avail = old_data.get("available", 0)
        new_avail = new_data.get("available", 0)
        if old_avail != new_avail:
            return {"available": {"was": old_avail, "now": new_avail}}
        return None

    # Generic: compare top-level counts
    for key in ("total", "count", "file_count", "dir_count"):
        if key in old_data and key in new_data and old_data[key] != new_data[key]:
            delta[key] = {"was": old_data[key], "now": new_data[key]}
    return delta or None
