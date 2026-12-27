"""Library catalogue lookups for names shared between ecosystems."""

from __future__ import annotations

import pytest

from devops_control_plane.core.services.audit.catalog import classify_deps, lookup


@pytest.mark.parametrize("name", ["redis", "stripe"])
def test_shared_name_follows_the_ecosystem(name: str) -> None:
    assert lookup(name, "python")["ecosystem"] == "python"
    assert lookup(name, "node")["ecosystem"] == "node"


def test_redis_crate() -> None:
    assert lookup("redis", "rust")["ecosystem"] == "rust"


def test_unknown_ecosystem_uses_the_default_entry() -> None:
    assert lookup("redis")["ecosystem"] == "python"
    assert lookup("redis", "go")["ecosystem"] == "python"


def test_classify_deps_passes_the_ecosystem() -> None:
    result = classify_deps([
        {"name": "redis", "ecosystem": "node"},
        {"name": "no-such-library", "ecosystem": "python"},
    ])
    assert result["redis"]["ecosystem"] == "node"
    assert result["no-such-library"] is None
