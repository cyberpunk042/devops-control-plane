"""Commands that reported success, nothing or a crash instead of the problem."""

from __future__ import annotations

import json
import subprocess
import tomllib
from pathlib import Path

import pytest
from click.testing import CliRunner

from devops_control_plane.core.services.dns.cdn_ops import generate_dns_records
from devops_control_plane.core.services.git.ops import git_status
from devops_control_plane.core.services.quality.ops import generate_quality_config
from devops_control_plane.core.services.secrets import env_ops, ops as secrets_ops
from devops_control_plane.core.services.security.scan import scan_secrets
from devops_control_plane.core.services.testing import run as testing_run
from devops_control_plane.main import cli


@pytest.fixture()
def project(tmp_path: Path) -> Path:
    (tmp_path / "project.yml").write_text(
        "name: shop\n"
        "environments:\n  - name: staging\n  - name: live\n    default: true\n"
        "modules:\n  - name: api\n    path: api\n"
    )
    for name in ("api", "web"):
        (tmp_path / name).mkdir()
        (tmp_path / name / "go.mod").write_text(f"module {name}\n\ngo 1.22\n")
    return tmp_path


def _run(root: Path, *args: str) -> tuple[int, str]:
    result = CliRunner().invoke(cli, ["--config", str(root / "project.yml"), *args])
    assert result.exception is None or isinstance(result.exception, SystemExit)
    return result.exit_code, result.output


def test_git_status_before_the_first_commit(tmp_path: Path) -> None:
    subprocess.run(["git", "init", "-q", "-b", "trunk"], cwd=tmp_path, check=True)
    (tmp_path / "a").write_text("a")
    status = git_status(tmp_path)
    assert status["branch"] == "trunk"
    assert status["untracked"] == ["a"]


@pytest.mark.parametrize("kind", ["ssh-ed25519", "ssh-rsa", "cert-selfsigned"])
def test_a_missing_key_tool_is_named(kind: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(secrets_ops.shutil, "which", lambda _: None)
    assert "isn't installed" in secrets_ops.generate_key(kind)["error"]


def test_cleanup_of_an_unknown_environment(tmp_path: Path) -> None:
    assert "no .env.qa" in env_ops.cleanup_environment(tmp_path, "qa")["error"]
    (tmp_path / ".env.qa").write_text("A=1\n")
    assert env_ops.cleanup_environment(tmp_path, "qa")["files"] == [".env.qa"]


def test_cleanup_says_when_github_failed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(env_ops.shutil, "which", lambda _: None)
    (tmp_path / ".env.qa").write_text("A=1\n")
    result = env_ops.cleanup_environment(tmp_path, "qa", delete_github=True)
    assert "GitHub environment not deleted" in result["error"]
    assert ".env.qa" in result["error"]


def test_generated_ruff_config_is_valid(tmp_path: Path) -> None:
    files = {f["path"]: f["content"] for f in generate_quality_config(tmp_path, "python")["files"]}
    config = tomllib.loads(files["ruff.toml"])
    assert config["line-length"] == 100
    assert set(config) == {"target-version", "line-length", "lint", "format"}


def test_pages_segments_are_checked(project: Path) -> None:
    code, out = _run(project, "pages", "add", "docs", "-b", "nope", "-s", "api")
    assert code == 1 and "Unknown builder 'nope'" in out and "docusaurus" in out
    code, out = _run(project, "pages", "add", "docs", "-b", "raw", "-s", "missing")
    assert code == 1 and "Source folder not found: missing" in out
    code, out = _run(project, "pages", "remove", "docs")
    assert code == 1 and "not found" in out
    assert _run(project, "pages", "add", "docs", "-b", "raw", "-s", "api")[0] == 0
    assert _run(project, "pages", "remove", "docs")[0] == 0


@pytest.mark.parametrize("domain", ["bad domain", "", "localhost", "-a.com", "a..com", "a.com;x"])
def test_dns_refuses_what_is_not_a_domain(domain: str) -> None:
    assert "Not a domain name" in generate_dns_records(domain)["error"]


def test_dns_generate() -> None:
    assert "Unknown mail provider: gogle" in generate_dns_records("a.com", mail_provider="gogle")["error"]
    assert "$ORIGIN shop.example.com." in generate_dns_records("Shop.Example.com.")["zone_file"]


@pytest.mark.parametrize(("output", "expected"), [
    ("python: No module named pytest", "pytest isn't installed"),
    ("error: unrecognized arguments: --cov=src", "pip install pytest-cov"),
])
def test_coverage_says_what_is_missing(
    project: Path, monkeypatch: pytest.MonkeyPatch, output: str, expected: str,
) -> None:
    monkeypatch.setattr(
        testing_run.subprocess, "run",
        lambda cmd, **_: subprocess.CompletedProcess(cmd, 4, "", output),
    )
    code, out = _run(project, "testing", "coverage")
    assert code == 1 and expected in out
    assert _run(project, "testing", "coverage", "--json")[0] == 1


def test_status_shows_the_active_environment(project: Path) -> None:
    assert "active" not in _run(project, "status")[1]
    (project / ".env.active").write_text("staging")
    out = _run(project, "status")[1]
    assert "staging ← active" in out and "live (default)" in out


def test_run_checks_and_passes_on_the_environment(project: Path) -> None:
    code, out = _run(project, "run", "test", "--env", "qa")
    assert code == 1 and "Unknown environment 'qa'. In project.yml: staging, live" in out
    for args, expected in (((), "live"), (("--env", "staging"), "staging")):
        assert _run(project, "run", "test", "--mock", *args)[0] == 0
        last = (project / ".state" / "audit.ndjson").read_text().splitlines()[-1]
        assert json.loads(last)["environment"] == expected


def test_commands_receive_the_environment(tmp_path: Path) -> None:
    from devops_control_plane.adapters.registry import AdapterRegistry
    from devops_control_plane.adapters.shell.command import ShellCommandAdapter
    from devops_control_plane.core.models.action import Action

    registry = AdapterRegistry()
    registry.register(ShellCommandAdapter())
    receipt = registry.execute_action(
        Action(id="a", adapter="shell", capability="x", params={"command": "echo $DCP_ENV"}),
        project_root=str(tmp_path), environment="staging",
    )
    assert receipt.output.strip() == "staging"


def test_detect_lists_modules_missing_from_the_file(project: Path) -> None:
    out = _run(project, "detect")[1]
    assert "Found, but not in project.yml" in out
    assert "web [go]" in out


def test_secret_scan_skips_build_caches(tmp_path: Path) -> None:
    secret = 'key = "AKIA' + 'Q3EGRFW7JMXN5T2K"\n'
    for folder in ("target", "src"):
        (tmp_path / folder).mkdir()
        (tmp_path / folder / "a.py").write_text(secret)
    (tmp_path / "target" / "CACHEDIR.TAG").write_text("Signature: 8a477f597d28d172789f06886806bc55")
    assert {f["file"] for f in scan_secrets(tmp_path)["findings"]} == {"src/a.py"}
