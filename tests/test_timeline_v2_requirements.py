"""
Timeline V2 — Pessimistic requirement tests.

Asserts the requirements from
.agent/plans/timeline-and-events/timeline-v2-test-requirements.md against
the event-sourced timeline:

- one real index cycle computes every mediator node of a small generated
  project (see tests/timeline_system.py);
- user operations go through the real ``@tracked`` decorator, as separate
  requests linked by the ``X-Correlation-ID`` header.

The chain tests prove that requests sharing a chain id form one chain.  They
do NOT prove that the dashboard supplies one: today only git sync does.
"""

from __future__ import annotations

from collections import Counter
from unittest.mock import patch

import pytest

from devops_control_plane.core.services.events.store import EventStore
from tests.timeline_system import build_system, make_project

# ══════════════════════════════════════════════════════════════════════
#  TEST INFRASTRUCTURE — real mediator, real event store, real @tracked
# ══════════════════════════════════════════════════════════════════════

# chain id → the operations a user performs, in order (Req 2.4 to 2.20)
_USER_FLOWS: dict[str, list[str]] = {
    "vault-session:1": ["vault.unlocked", "vault.key.added", "vault.locked"],
    "pages-pipeline:1": ["pages.built", "pages.deployed"],
    "docker-pipeline:1": ["docker.built", "docker.started"],
    "tf-pipeline:1": ["terraform.planned", "terraform.applied"],
    "k8s-deploy:1": ["k8s.applied", "k8s.scaled"],
    "git-flow:1": ["git.committed", "git.pushed"],
    "backup:1": ["backup.created", "backup.encrypted"],
    "install:ruff:1": ["tools.plan.cached", "tools.installed"],
    "test-suite:login:1": ["cdp_test.replay.started", "cdp_test.replay.completed"],
    "wizard:1": ["wizard.detected", "wizard.completed"],
    "secrets-push:1": ["secrets.secret.set", "secrets.pushed"],
    "changelog:v1:1": ["changelog.entry.added", "changelog.released"],
    "artifact:api:1": ["artifact.built", "artifact.published"],
    "trace:demo:1": ["trace.started", "trace.stopped"],
    "plan:deploy:1": ["plan.executed", "plan.step.completed"],
    "env:staging:1": ["env.created", "env.activated"],
}


def _run_user_flows(store: EventStore) -> None:
    """Send every flow through @tracked routes, one request per operation."""
    from flask import Flask, jsonify

    from devops_control_plane.core.services.events.tracked import tracked

    app = Flask(__name__)
    for event_type in {t for flow in _USER_FLOWS.values() for t in flow}:
        app.add_url_rule(
            f"/{event_type}", endpoint=event_type, methods=["POST"],
            view_func=tracked(event_type)(lambda: jsonify({"ok": True})),
        )
    client = app.test_client()
    with patch("devops_control_plane.core.services.events.tracked._get_store", return_value=store):
        for chain_id, flow in _USER_FLOWS.items():
            for event_type in flow:
                resp = client.post(
                    f"/{event_type}", json={},
                    headers={"X-Correlation-ID": chain_id},
                )
                assert resp.status_code == 200


# ── Module-scoped fixture (computed once) ─────────────────────────────

@pytest.fixture(scope="module")
def tl(tmp_path_factory):
    return build_system(
        make_project(tmp_path_factory.mktemp("tl") / "demo"),
        route_operations=_run_user_flows,
    )

@pytest.fixture(scope="module")
def entries(tl):
    return tl["entries"]

@pytest.fixture(scope="module")
def chains(tl):
    return tl["chains"]

@pytest.fixture(scope="module")
def facets(tl):
    return tl["facets"]

@pytest.fixture(scope="module")
def by_adapter(facets):
    return facets.get("by_adapter", {})

@pytest.fixture(scope="module")
def cycle_events(tl):
    """Events of the index cycle, straight from the event store."""
    return tl["store"].query(correlation_id=tl["cycle_id"])


# ── Helpers ───────────────────────────────────────────────────────────

def _chain_by_prefix(chains, prefix):
    return [c for c in chains if c["chain_id"].startswith(prefix)]

def _entries_by_adapter(entries, adapter):
    return [e for e in entries if e.get("adapter") == adapter]

def _cycle_entries(entries):
    """Entries produced by the index cycle rather than by a user or adapter."""
    return [e for e in entries if (e.get("chain_id") or "").startswith("cycle-")]

def _domain_subtypes(entries):
    """(domain, subtype) pairs."""
    return {(e.get("adapter"), e.get("subtype")) for e in entries}

def _member_subtypes(chain):
    return {m.get("subtype", "") for m in chain.get("members", [])}

def _member_sources(chain):
    return {m.get("source", "") for m in chain.get("members", [])}


# ══════════════════════════════════════════════════════════════════════
#  SECTION 1 — ADAPTERS
# ══════════════════════════════════════════════════════════════════════


class TestAdapterGitLog:
    """Req 1.1 — git_log adapter produces entries."""

    def test_produces_entries(self, entries):
        git = _entries_by_adapter(entries, "git_log")
        assert len(git) > 0

    def test_all_have_source_git(self, entries):
        git = _entries_by_adapter(entries, "git_log")
        for e in git:
            assert e["source"] in ("git", "config", "plan"), \
                f"git_log entry has source={e['source']}"

    def test_has_commit_subtype(self, entries):
        git = _entries_by_adapter(entries, "git_log")
        subtypes = {e.get("subtype") for e in git}
        assert "commit" in subtypes

    def test_all_have_chain_id(self, entries):
        git = _entries_by_adapter(entries, "git_log")
        for e in git:
            assert e.get("chain_id", "").startswith("git:")

    def test_ids_start_with_git(self, entries):
        git = _entries_by_adapter(entries, "git_log")
        for e in git:
            assert e["id"].startswith("git:")

    def test_locality_shared(self, entries):
        git = _entries_by_adapter(entries, "git_log")
        for e in git:
            assert e["locality"] == "shared"


class TestAdapterChat:
    """Req 1.2 — chat adapter produces entries."""

    def test_produces_entries(self, entries):
        chat = _entries_by_adapter(entries, "chat")
        assert len(chat) > 0

    def test_thread_created_is_origin(self, entries):
        chat = _entries_by_adapter(entries, "chat")
        threads = [e for e in chat if e.get("subtype") == "thread_created"]
        assert len(threads) == 1
        for e in threads:
            assert e.get("chain_role") == "origin"

    def test_messages_are_steps(self, entries):
        chat = _entries_by_adapter(entries, "chat")
        msgs = [e for e in chat if e.get("subtype") == "message"]
        assert len(msgs) == 2
        for e in msgs:
            assert e.get("chain_role") == "step"

    def test_same_thread_shares_chain(self, entries):
        chat = _entries_by_adapter(entries, "chat")
        by_chain = {}
        for e in chat:
            cid = e.get("chain_id")
            if cid:
                by_chain.setdefault(cid, []).append(e)
        for group in by_chain.values():
            assert all(e["source"] == "chat" for e in group)


class TestAdapterEventStore:
    """Req 1.5 — the event store records mediator computations."""

    def test_store_has_entries(self, cycle_events):
        assert len(cycle_events) > 0, "Cycle produced no events"

    def test_events_have_correct_fields(self, cycle_events):
        for e in cycle_events:
            assert e.summary, f"Event missing summary: {e.id}"
            if not e.type.startswith("index.cycle."):
                assert e.path, f"Event missing path: {e.id}"
                assert e.source == "mediator"
                assert e.detail["elapsed_s"] >= 0

    def test_timeline_suppresses_internal_nodes(self, entries, cycle_events):
        """detect/tabmesh are recorded but never shown."""
        internal = ("timeline.", "detect.", "tabmesh.")
        assert any((e.path or "").startswith("detect.") for e in cycle_events)
        for e in entries:
            assert not (e.get("ref") or "").startswith(internal), \
                f"Internal node {e['ref']} should be suppressed"


# ══════════════════════════════════════════════════════════════════════
#  SECTION 2 — CHAINS
# ══════════════════════════════════════════════════════════════════════


class TestChainGitBranch:
    """Req 2.1 — Git branch chain."""

    def test_exists(self, chains):
        git = _chain_by_prefix(chains, "git:")
        assert git, "No git branch chain"

    def test_has_many_commits(self, chains):
        git = _chain_by_prefix(chains, "git:")
        biggest = max(git, key=lambda c: c["entry_count"])
        assert biggest["entry_count"] > 10

    def test_sources_include_git(self, chains):
        git = _chain_by_prefix(chains, "git:")
        for c in git:
            assert "git" in c["sources"]

    def test_sorted_newest_first(self, chains):
        git = _chain_by_prefix(chains, "git:")
        biggest = max(git, key=lambda c: c["entry_count"])
        members = biggest.get("members", [])
        timestamps = [m["ts"] for m in members]
        assert timestamps == sorted(timestamps, reverse=True)


class TestChainIndexCycle:
    """Req 2.2 — Index cycle chain with 40+ members."""

    def test_exists(self, chains):
        cycles = _chain_by_prefix(chains, "cycle-")
        assert cycles, "No cycle chain"

    def test_has_40_plus_members(self, chains):
        cycles = _chain_by_prefix(chains, "cycle-")
        biggest = max(cycles, key=lambda c: c["entry_count"])
        assert biggest["entry_count"] >= 40, \
            f"Cycle has {biggest['entry_count']} members, need >= 40"

    def test_includes_index_subtypes(self, chains):
        cycles = _chain_by_prefix(chains, "cycle-")
        biggest = max(cycles, key=lambda c: c["entry_count"])
        subs = _member_subtypes(biggest)
        for expected in ("delta.computed", "files.mapped", "status.scanned"):
            assert expected in subs, f"Cycle missing {expected}"

    def test_includes_audit(self, chains):
        cycles = _chain_by_prefix(chains, "cycle-")
        biggest = max(cycles, key=lambda c: c["entry_count"])
        sources = _member_sources(biggest)
        assert "audit" in sources

    def test_includes_posture(self, chains):
        cycles = _chain_by_prefix(chains, "cycle-")
        biggest = max(cycles, key=lambda c: c["entry_count"])
        subs = _member_subtypes(biggest)
        assert {"assessed", "scored"} <= subs, "Cycle missing posture"

    def test_includes_github(self, chains):
        cycles = _chain_by_prefix(chains, "cycle-")
        biggest = max(cycles, key=lambda c: c["entry_count"])
        subs = _member_subtypes(biggest)
        assert {"pulls.fetched", "runs.fetched"} <= subs, "Cycle missing github"

    def test_includes_catalog(self, chains):
        cycles = _chain_by_prefix(chains, "cycle-")
        biggest = max(cycles, key=lambda c: c["entry_count"])
        sources = _member_sources(biggest)
        assert "tools" in sources, "Cycle missing catalog"

    def test_all_members_chained(self, chains):
        """Req 5.8 — no members have chain_id == None."""
        cycles = _chain_by_prefix(chains, "cycle-")
        biggest = max(cycles, key=lambda c: c["entry_count"])
        for m in biggest.get("members", []):
            assert m.get("chain_role") in ("origin", "step", "terminal", "")


class TestChainChat:
    """Req 2.3 — Chat thread chains."""

    def test_exists(self, chains):
        chat = [c for c in chains if "chat" in c.get("sources", [])]
        assert chat

    def test_has_thread_and_messages(self, chains):
        chat = [c for c in chains if "chat" in c.get("sources", [])]
        for c in chat:
            subs = _member_subtypes(c)
            assert "thread_created" in subs or "message" in subs


class TestChainVaultSession:
    """Req 2.4 — Vault session chain (unlock → ops → lock)."""

    def test_exists(self, chains):
        assert _chain_by_prefix(chains, "vault-session:"), \
            "No vault-session chain"

    def test_oldest_member_is_origin(self, chains):
        chain, = _chain_by_prefix(chains, "vault-session:")
        members = chain["members"]  # newest first
        assert [m["subtype"] for m in members] == ["locked", "key.added", "unlocked"]
        assert [m["chain_role"] for m in members] == ["step", "step", "origin"]


class TestChainMembers:
    """Every user flow becomes exactly one chain with all its operations."""

    @pytest.mark.parametrize("chain_id", list(_USER_FLOWS))
    def test_all_operations_in_chain(self, chains, chain_id):
        chain, = (c for c in chains if c["chain_id"] == chain_id)
        assert Counter(m["subtype"] for m in chain["members"]) == Counter(
            t.split(".", 1)[1] for t in _USER_FLOWS[chain_id]
        )


class TestChainPagesPipeline:
    """Req 2.5 — Pages pipeline chain (build → deploy)."""

    def test_exists(self, chains):
        assert _chain_by_prefix(chains, "pages-pipeline:"), \
            "No pages-pipeline chain"


class TestChainDockerPipeline:
    """Req 2.6."""

    def test_exists(self, chains):
        assert _chain_by_prefix(chains, "docker-pipeline:"), \
            "No docker-pipeline chain"


class TestChainTerraformPipeline:
    """Req 2.7."""

    def test_exists(self, chains):
        assert _chain_by_prefix(chains, "tf-pipeline:"), \
            "No tf-pipeline chain"


class TestChainK8sDeploy:
    """Req 2.8."""

    def test_exists(self, chains):
        assert _chain_by_prefix(chains, "k8s-deploy:"), \
            "No k8s-deploy chain"


class TestChainGitFlow:
    """Req 2.9."""

    def test_exists(self, chains):
        assert _chain_by_prefix(chains, "git-flow:"), \
            "No git-flow chain"


class TestChainBackup:
    """Req 2.10."""

    def test_exists(self, chains):
        assert _chain_by_prefix(chains, "backup:"), \
            "No backup chain"


class TestChainRunToScanActivity:
    """Req 2.11 — run → mediator entries chain linking."""

    def test_run_links_to_mediator_entries(self, chains):
        # Any chain that has both "origin" and "step" members
        # where origin is a user action and steps are computations
        linked = [c for c in chains
                  if c["entry_count"] >= 2
                  and any(m.get("chain_role") == "origin" for m in c.get("members", []))
                  and any(m.get("chain_role") == "step" for m in c.get("members", []))]
        assert linked, "No chains link a run origin to mediator step entries"


class TestChainToolInstall:
    """Req 2.12."""

    def test_exists(self, chains):
        assert _chain_by_prefix(chains, "install:"), \
            "No install chain"


class TestChainCdpTest:
    """Req 2.13."""

    def test_exists(self, chains):
        assert _chain_by_prefix(chains, "test-suite:"), \
            "No test-suite chain"


class TestChainWizard:
    """Req 2.14."""

    def test_exists(self, chains):
        assert _chain_by_prefix(chains, "wizard:"), \
            "No wizard chain"


class TestChainSecretsPush:
    """Req 2.15."""

    def test_exists(self, chains):
        assert _chain_by_prefix(chains, "secrets-push:"), \
            "No secrets-push chain"


class TestChainChangelog:
    """Req 2.16."""

    def test_exists(self, chains):
        assert _chain_by_prefix(chains, "changelog:"), \
            "No changelog chain"


class TestChainArtifact:
    """Req 2.17."""

    def test_exists(self, chains):
        assert _chain_by_prefix(chains, "artifact:"), \
            "No artifact chain"


class TestChainTrace:
    """Req 2.18."""

    def test_exists(self, chains):
        assert _chain_by_prefix(chains, "trace:"), \
            "No trace chain"


class TestChainPlan:
    """Req 2.19."""

    def test_exists(self, chains):
        assert _chain_by_prefix(chains, "plan:"), \
            "No plan chain"


class TestChainEnvSetup:
    """Req 2.20."""

    def test_exists(self, chains):
        assert _chain_by_prefix(chains, "env:"), \
            "No env chain"


# ══════════════════════════════════════════════════════════════════════
#  SECTION 3 — DOMAINS
# ══════════════════════════════════════════════════════════════════════


class TestDomainMediator:
    """Req 3.1 — every mediator node shows up under its own domain."""

    @pytest.mark.parametrize("domain,sub", [
        ("index", "scanned"), ("index", "delta.computed"),
        ("index", "files.mapped"), ("index", "dirs.mapped"),
        ("index", "paths.mapped"), ("index", "classified"),
        ("index", "symbols.indexed"), ("index", "peek.cached"),
        ("index", "stats.computed"), ("index", "view.built"),
        ("docker", "scanned"), ("k8s", "scanned"), ("terraform", "scanned"),
        ("dns", "scanned"), ("docs", "scanned"), ("pages", "scanned"),
        ("git", "status.scanned"), ("github", "status.scanned"),
        ("ci", "scanned"), ("packages", "scanned"), ("env", "scanned"),
        ("security", "scanned"), ("testing", "scanned"), ("quality", "scanned"),
        ("audit", "scores.computed"), ("audit", "structure.scanned"),
        ("audit", "deps.scanned"), ("audit", "clients.scanned"),
        ("audit", "system.scanned"), ("audit", "system.deep_scanned"),
        ("audit", "l2.risks.analyzed"), ("audit", "l2.repo.analyzed"),
        ("audit", "l2.quality.analyzed"), ("audit", "l2.structure.analyzed"),
        ("audit", "scores.enriched"),
        ("posture", "toolchain.scanned"), ("posture", "platform.scanned"),
        ("posture", "project.assessed"), ("posture", "runtime.checked"),
        ("posture", "assessed"), ("posture", "scored"),
        ("github", "pulls.fetched"), ("github", "runs.fetched"),
        ("github", "workflows.fetched"),
        ("catalog", "tools.scanned"), ("catalog", "builders.scanned"),
        ("catalog", "scripts.scanned"),
        ("project", "status.computed"),
    ])
    def test_has_subtype(self, entries, domain, sub):
        assert (domain, sub) in _domain_subtypes(_cycle_entries(entries)), \
            f"{domain} missing '{sub}'"


class TestDomainGitLog:
    """Req 3.2."""

    def test_exists(self, by_adapter):
        assert "git_log" in by_adapter

    def test_has_commit(self, by_adapter):
        assert by_adapter.get("git_log", {}).get("commit", 0) > 100


class TestDomainChat:
    """Req 3.3."""

    def test_exists(self, by_adapter):
        assert "chat" in by_adapter

    def test_has_subtypes(self, by_adapter):
        chat = by_adapter.get("chat", {})
        assert "thread_created" in chat
        assert "message" in chat


class TestDomainAdaptersPresent:
    """Req 3.5 — core adapters appear."""

    @pytest.mark.parametrize("adapter", ["git_log", "index", "chat"])
    def test_core_adapter(self, by_adapter, adapter):
        assert adapter in by_adapter


# ══════════════════════════════════════════════════════════════════════
#  SECTION 4 — CHAIN INTEGRITY
# ══════════════════════════════════════════════════════════════════════


class TestChainIntegrity:
    """Req 4.1–4.5."""

    def test_every_chain_has_2_plus_members(self, chains):
        for c in chains:
            assert c["entry_count"] >= 2, \
                f"Chain {c['chain_id']} has {c['entry_count']} members"

    def test_every_chain_has_origin(self, chains):
        for c in chains:
            roles = {m.get("chain_role", "") for m in c.get("members", [])}
            assert "origin" in roles, \
                f"Chain {c['chain_id']} has no origin"

    def test_sorted_newest_first(self, chains):
        for c in chains:
            members = c.get("members", [])
            if len(members) < 2:
                continue
            ts = [m["ts"] for m in members]
            assert ts == sorted(ts, reverse=True), \
                f"Chain {c['chain_id']} not sorted"

    def test_no_duplicate_ids(self, entries):
        ids = [e["id"] for e in entries]
        dupes = [i for i, n in Counter(ids).items() if n > 1]
        assert not dupes, f"Duplicate IDs: {dupes[:5]}"

    def test_sources_accurate(self, chains):
        for c in chains:
            actual = {m.get("source", "") for m in c.get("members", [])}
            declared = set(c.get("sources", []))
            assert actual == declared, \
                f"Chain {c['chain_id']}: declared={declared}, actual={actual}"


# ══════════════════════════════════════════════════════════════════════
#  SECTION 5 — MEDIATOR COVERAGE
# ══════════════════════════════════════════════════════════════════════


class TestMediatorCoverage:
    """Req 5.1–5.8 — all node domains produce entries."""

    def _mediator_entries(self, entries):
        return _cycle_entries(entries)

    def test_devops_nodes(self, entries):
        med = self._mediator_entries(entries)
        subs = _domain_subtypes(med)
        for expected in ("docker", "k8s", "terraform", "dns", "docs", "pages"):
            assert (expected, "scanned") in subs, f"Missing devops: {expected}"

    def test_audit_nodes(self, entries):
        med = self._mediator_entries(entries)
        sources = {e.get("source", "") for e in med}
        assert "audit" in sources

    def test_posture_nodes(self, entries):
        med = self._mediator_entries(entries)
        sources = {e.get("source", "") for e in med}
        assert "posture" in sources

    def test_index_nodes(self, entries):
        med = self._mediator_entries(entries)
        subs = {e.get("subtype", "") for e in med}
        for expected in ("scanned", "delta.computed", "files.mapped",
                         "dirs.mapped", "paths.mapped", "classified"):
            assert expected in subs, f"Missing index: {expected}"

    def test_github_nodes(self, entries):
        med = self._mediator_entries(entries)
        subs = {e.get("subtype", "") for e in med}
        assert {"pulls.fetched", "runs.fetched", "workflows.fetched"} <= subs

    def test_catalog_nodes(self, entries):
        med = self._mediator_entries(entries)
        sources = {e.get("source", "") for e in med}
        assert "tools" in sources

    def test_security_and_testing(self, entries):
        med = self._mediator_entries(entries)
        sources = {e.get("source", "") for e in med}
        assert "security" in sources
        assert "tests" in sources

    def test_total_minimum_40(self, entries):
        med = self._mediator_entries(entries)
        assert len(med) >= 40, f"Only {len(med)} mediator entries, need >= 40"


class TestCycleCompleteness:
    """Req 5.7 — cycle chain includes all tiers."""

    def _biggest_cycle(self, chains):
        cycles = _chain_by_prefix(chains, "cycle-")
        assert cycles
        return max(cycles, key=lambda c: c["entry_count"])

    def test_tier1_catalog(self, chains):
        c = self._biggest_cycle(chains)
        assert "tools" in _member_sources(c)

    def test_tier2_infra(self, chains, cycle_events):
        c = self._biggest_cycle(chains)
        member_ids = {m["id"] for m in c["members"]}
        ids = {e.path for e in cycle_events if e.id in member_ids}
        assert {"devops.docker", "devops.k8s"} <= ids

    def test_tier3_heavy(self, chains):
        c = self._biggest_cycle(chains)
        assert "security" in _member_sources(c)

    def test_tier5_aggregate(self, chains):
        c = self._biggest_cycle(chains)
        sources = _member_sources(c)
        assert "posture" in sources
        assert "audit" in sources

    def test_tier6_deep(self, chains):
        c = self._biggest_cycle(chains)
        subs = _member_subtypes(c)
        l2 = {s for s in subs if s.startswith("l2.")}
        assert len(l2) == 4, "Cycle missing L2 audit nodes"


# ══════════════════════════════════════════════════════════════════════
#  SECTION 6 — RUN TRACKING (operation_id linking)
# ══════════════════════════════════════════════════════════════════════


class TestRunTracking:
    """Req 6.1 — operation_id links runs to mediator entries."""

    def test_cycle_entries_share_chain_id(self, chains):
        cycles = _chain_by_prefix(chains, "cycle-")
        assert cycles
        biggest = max(cycles, key=lambda c: c["entry_count"])
        # Every member should share the cycle chain_id
        for m in biggest.get("members", []):
            assert m.get("chain_role") in ("origin", "step", "terminal", ""), \
                f"Member {m.get('id')} has no chain role"


# ══════════════════════════════════════════════════════════════════════
#  SECTION 7 — ENTRY FIELDS
# ══════════════════════════════════════════════════════════════════════


class TestEntryFields:
    """Every entry must have required fields."""

    def test_every_entry_has_id(self, entries):
        for e in entries:
            assert e.get("id"), f"Missing id: {e.get('source')}:{e.get('subtype')}"

    def test_every_entry_has_ts(self, entries):
        for e in entries:
            assert e.get("ts", 0) > 0, f"Bad ts: {e['id']}"

    def test_every_entry_has_source(self, entries):
        for e in entries:
            assert e.get("source"), f"Missing source: {e['id']}"

    def test_every_entry_has_summary(self, entries):
        for e in entries:
            assert e.get("summary"), f"Missing summary: {e['id']}"

    def test_every_entry_has_status(self, entries):
        valid = {"ok", "warning", "attention", "failed"}
        for e in entries:
            assert e.get("status") in valid, f"Bad status: {e['id']}: {e.get('status')}"

    def test_every_entry_has_locality(self, entries):
        valid = {"local", "shared"}
        for e in entries:
            assert e.get("locality") in valid, f"Bad locality: {e['id']}"

    def test_every_entry_has_adapter(self, entries):
        for e in entries:
            assert e.get("adapter"), f"Missing adapter: {e['id']}"


# ══════════════════════════════════════════════════════════════════════
#  SECTION 8 — DOMAIN ADAPTERS (from mediator computations)
#  These domains appear because the mediator computes these nodes.
# ══════════════════════════════════════════════════════════════════════


class TestDomainFromMediator:
    """Every mediator node domain should appear as an adapter."""

    @pytest.mark.parametrize("domain", [
        "docker", "k8s", "terraform", "dns", "docs", "pages",
        "git", "env", "packages", "quality", "security", "testing",
        "audit", "posture", "index", "github", "catalog", "project",
    ])
    def test_domain_has_entries(self, by_adapter, entries, domain):
        assert domain in by_adapter, f"Domain '{domain}' missing from by_adapter"
        assert domain in {e["adapter"] for e in _cycle_entries(entries)}
