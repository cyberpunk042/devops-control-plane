"""
Tests are found in every language, and checks fit the project's stacks.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from devops_control_plane.core.services.audit.l2_risk import _testing_findings
from devops_control_plane.core.services.ci.ops import generate_ci_workflow
from devops_control_plane.core.services.detection import detect_stack_names
from devops_control_plane.core.services.metrics import ops as metrics
from devops_control_plane.core.services.quality import ops as quality
from devops_control_plane.core.services.testing.ops import testing_status
from devops_control_plane.core.services.testing.run import test_inventory as list_tests


def _write(root: Path, files: dict[str, str]) -> None:
    for name, content in files.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(content)


def _project(root: Path, *stacks: str) -> Path:
    modules = ", ".join(f"{{name: m{i}, path: ., stack: {s}}}" for i, s in enumerate(stacks))
    _write(root, {"project.yml": f"name: x\nmodules: [{modules}]\n"})
    return root


# ── Tests ───────────────────────────────────────────────────────────

WORKSPACE = {
    "Cargo.toml": '[workspace]\nmembers = ["crates/*"]\n',
    "crates/a/src/lib.rs": """
pub fn one() -> i32 { 1 }
// #[test] in a comment
#[cfg(test)]
mod tests {
    #[test]
    fn a() {}
    #[tokio::test]
    async fn b() {}
    #[test_log::something]
    fn not_a_test() {}
}
""",
    "crates/a/src/main.rs": "fn main() {}\n",
    "crates/a/tests/common/mod.rs": "pub fn helper() {}\n",
    "crates/a/tests/api.rs": "#[test]\nfn c() {}\n",
}


def test_rust_tests(tmp_path):
    _write(tmp_path, WORKSPACE)
    status = testing_status(tmp_path)
    assert status["has_tests"]
    stats = status["stats"]
    assert (stats["test_files"], stats["test_functions"], stats["source_files"]) == (2, 3, 2)
    assert stats["test_file_paths"] == ["crates/a/src/lib.rs", "crates/a/tests/api.rs"]


def test_several_languages(tmp_path):
    _write(tmp_path, WORKSPACE | {
        "tools/run.py": "",
        "tests/test_x.py": "class TestX:\n    def test_a(self): ...\nasync def test_b(): ...\n",
        "tests/helpers.py": "",
    })
    stats = testing_status(tmp_path)["stats"]
    assert (stats["test_files"], stats["test_functions"], stats["test_classes"]) == (3, 5, 1)

    inventory = list_tests(tmp_path)
    assert (inventory["total_files"], inventory["total_functions"]) == (3, 5)
    assert {f["path"]: f["framework"] for f in inventory["files"]} == {
        "crates/a/src/lib.rs": "cargo_test",
        "crates/a/tests/api.rs": "cargo_test",
        "tests/test_x.py": "pytest",
    }


def test_rust_without_tests(tmp_path):
    _write(tmp_path, {"Cargo.toml": '[package]\nname = "x"\n', "src/main.rs": "fn main() {}\n"})
    assert not testing_status(tmp_path)["has_tests"]


def test_too_few_tests_is_reported(tmp_path):
    _write(tmp_path, {f"src/m{i}.py": "" for i in range(20)} | {"tests/test_x.py": "def test_x(): ..."})
    [finding] = _testing_findings(tmp_path)
    assert finding["title"] == "Low test coverage"
    assert "pytest" in finding["detail"]


# ── Checks ──────────────────────────────────────────────────────────


@pytest.fixture
def ran(monkeypatch) -> list[str]:
    """Every tool is installed. Lists those that ran."""
    names: list[str] = []

    def run(args, **_):
        names.append(" ".join(args[:2]))
        return subprocess.CompletedProcess(args, 0, "", "")

    monkeypatch.setattr(quality.shutil, "which", lambda name, **_: f"/bin/{name}")
    monkeypatch.setattr(quality, "_run", run)
    return names


def test_only_the_tools_of_the_project_run(tmp_path, ran):
    quality.quality_run(_project(tmp_path, "rust-cli"))
    assert ran == ["cargo clippy", "cargo fmt", "cargo test"]


def test_a_named_tool_always_runs(tmp_path, ran):
    quality.quality_run(_project(tmp_path, "rust"), tool="ruff")
    assert ran == ["ruff check"]


def test_an_unknown_project_gets_every_tool(tmp_path, ran):
    quality.quality_run(tmp_path, category="lint")
    assert len(ran) == 5


def test_status_and_missing_tools_fit_the_stacks(tmp_path, monkeypatch):
    monkeypatch.setattr(quality.shutil, "which", lambda *_, **__: None)
    status = quality.quality_status(_project(tmp_path, "node"))
    assert {t["id"] for t in status["tools"]} == {"eslint", "prettier", "jest", "vitest"}
    assert {t["id"] for t in status["missing_tools"]} == {"eslint", "prettier"}


def test_health_score(tmp_path, ran, monkeypatch):
    # No type-checker exists for Rust: it isn't missing
    probe = metrics._probe_quality(_project(tmp_path, "rust"))
    assert (round(probe["score"], 2), probe["recommendations"]) == (1.0, [])

    monkeypatch.setattr(quality.shutil, "which", lambda *_, **__: None)
    probe = metrics._probe_quality(_project(tmp_path, "typescript"))
    assert probe["score"] == 0
    assert "Add type-checker (TypeScript Compiler)" in probe["recommendations"]
    assert "Add linter (ESLint)" in probe["recommendations"]

    probe = metrics._probe_quality(_project(tmp_path, "java-gradle"))
    assert (probe["score"], probe["recommendations"]) == (0.5, [])


# ── Stacks of a project ─────────────────────────────────────────────


def test_stack_names(tmp_path):
    assert detect_stack_names(tmp_path) == []
    assert detect_stack_names(_project(tmp_path, "python", "node", "python")) == ["python", "node"]


def test_detected_stacks_get_a_workflow(tmp_path):
    _write(tmp_path, {
        "project.yml": "name: x\nmodules: [{name: app, path: .}]\n",
        "go.mod": "module x\n",
    })
    assert "go test" in generate_ci_workflow(tmp_path)["file"]["content"]
