"""Manifests with empty or misplaced fields are reported, never a crash."""

from __future__ import annotations

import copy
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
import yaml

from devops_control_plane.core.services.k8s import k8s_status, validate_manifests

_POD = {
    "metadata": {"labels": {"app": "web"}, "annotations": {"a": "b"}},
    "spec": {
        "securityContext": {"runAsNonRoot": True},
        "volumes": [{"name": "data", "persistentVolumeClaim": {"claimName": "data"}}],
        "containers": [{
            "name": "web", "image": "web:1.0",
            "ports": [{"containerPort": 80, "name": "http"}],
            "env": [{"name": "A", "valueFrom": {"secretKeyRef": {"name": "s", "key": "k"}}}],
            "envFrom": [{"configMapRef": {"name": "c"}}],
            "resources": {"limits": {"cpu": "1"}, "requests": {"cpu": "1"}},
            "livenessProbe": {"httpGet": {"path": "/", "port": 80}},
            "volumeMounts": [{"name": "data", "mountPath": "/data"}],
        }],
    },
}


def _resource(kind: str, api: str, spec: dict[str, Any]) -> dict[str, Any]:
    metadata = {"name": "web", "namespace": "shop", "labels": {"app": "web"}, "annotations": {}}
    return {"apiVersion": api, "kind": kind, "metadata": metadata, "spec": spec}


_SELECTOR = {"matchLabels": {"app": "web"}}
RESOURCES = [
    _resource("Deployment", "apps/v1", {
        "replicas": 2, "selector": _SELECTOR, "template": _POD,
        "strategy": {"type": "RollingUpdate", "rollingUpdate": {"maxSurge": 1}},
    }),
    _resource("StatefulSet", "apps/v1", {
        "serviceName": "web", "selector": _SELECTOR, "template": _POD, "volumeClaimTemplates": [],
    }),
    _resource("DaemonSet", "apps/v1", {"selector": _SELECTOR, "template": _POD}),
    _resource("Job", "batch/v1", {"template": _POD}),
    _resource("CronJob", "batch/v1", {
        "schedule": "* * * * *", "jobTemplate": {"spec": {"template": _POD}},
    }),
    _resource("Pod", "v1", _POD["spec"]),
    _resource("Service", "v1", {"selector": {"app": "web"}, "ports": [{"port": 80}]}),
    _resource("Ingress", "networking.k8s.io/v1", {"rules": [{"host": "a.b", "http": {"paths": [
        {"path": "/", "backend": {"service": {"name": "web", "port": {"number": 80}}}},
    ]}}]}),
    _resource("HorizontalPodAutoscaler", "autoscaling/v2", {
        "scaleTargetRef": {"kind": "Deployment", "name": "web"}, "maxReplicas": 3,
    }),
    _resource("PersistentVolumeClaim", "v1", {
        "accessModes": ["ReadWriteOnce"], "resources": {"requests": {"storage": "1Gi"}},
    }),
]


def _paths(value: Any, path: tuple = ()) -> Iterator[tuple]:
    items = value.items() if isinstance(value, dict) else (
        enumerate(value) if isinstance(value, list) else ()
    )
    for key, child in items:
        yield (*path, key)
        yield from _paths(child, (*path, key))


def _write(project: Path, *resources: Any) -> None:
    (project / "k8s").mkdir(exist_ok=True)
    (project / "k8s" / "all.yaml").write_text(yaml.safe_dump_all(resources), encoding="utf-8")


@pytest.fixture(autouse=True)
def no_tools(monkeypatch) -> None:
    """Don't look for kubectl and others: slow, and not needed here."""
    def missing(*_args: Any, **_kwargs: Any) -> None:
        raise FileNotFoundError

    monkeypatch.setattr("subprocess.run", missing)
    monkeypatch.setattr("shutil.which", lambda _name: None)


def _without(resource: dict[str, Any], path: tuple) -> dict[str, Any]:
    changed = copy.deepcopy(resource)
    parent = changed
    for key in path[:-1]:
        parent = parent[key]
    parent[path[-1]] = None
    return changed


@pytest.mark.parametrize("resource", RESOURCES, ids=lambda r: r["kind"])
def test_any_field_can_be_empty(tmp_path: Path, resource: dict) -> None:
    others = [r for r in RESOURCES if r is not resource]
    variants = [_without(resource, path) for path in _paths(resource)]
    _write(tmp_path, *variants, *others)
    assert k8s_status(tmp_path)["has_k8s"]
    assert validate_manifests(tmp_path)["issues"]


@pytest.mark.parametrize("metadata", [None, "web", []])
def test_missing_name_is_reported(tmp_path: Path, metadata: Any) -> None:
    _write(tmp_path, {"apiVersion": "v1", "kind": "ConfigMap", "metadata": metadata})
    messages = [i["message"] for i in validate_manifests(tmp_path)["issues"]]
    assert "ConfigMap: missing metadata.name" in messages
