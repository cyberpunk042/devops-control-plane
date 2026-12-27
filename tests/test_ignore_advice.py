"""
What we advise to ignore never leaves out a file that a build needs.
"""

from __future__ import annotations

import subprocess

import pytest

from devops_control_plane.core.services.generators.dockerignore import generate_dockerignore
from devops_control_plane.core.services.security.scan import generate_gitignore, gitignore_analysis


def _ignored(root, stacks: list[str], path: str) -> bool:
    """Whether git ignores a file under the .gitignore we generate."""
    if not (root / ".git").is_dir():
        subprocess.run(["git", "init", "-q"], cwd=root, check=True)
    (root / ".gitignore").write_text(generate_gitignore(root, stacks)["file"]["content"])
    return subprocess.run(["git", "check-ignore", "-q", path], cwd=root).returncode == 0


@pytest.mark.parametrize(("stack", "path"), [
    ("rust", "Cargo.lock"),
    ("rust-cli", "Cargo.lock"),
    ("java-gradle", "gradle/wrapper/gradle-wrapper.jar"),
    ("java-gradle-spring", "gradle/wrapper/gradle-wrapper.jar"),
    ("java-maven", ".mvn/wrapper/maven-wrapper.jar"),
    ("java-gradle", "src/target/Goal.java"),
])
def test_needed_files_are_kept(tmp_path, stack, path):
    assert not _ignored(tmp_path, [stack], path)
    assert path.rsplit("/", 1)[-1] not in generate_dockerignore(tmp_path, [stack]).content
    assert "*.jar" not in generate_dockerignore(tmp_path, [stack]).content


@pytest.mark.parametrize(("stack", "path"), [
    ("rust", "target/debug/app"),
    ("java-gradle", "build/libs/app.jar"),
    ("java-gradle", ".gradle/x"),
    ("java-gradle-spring", "build/libs/app.jar"),
    ("java-maven", "target/app.jar"),
    ("java-maven-spring", "Main.class"),
    ("python-flask", "__pycache__/x.pyc"),
])
def test_build_results_are_ignored(tmp_path, stack, path):
    assert _ignored(tmp_path, [stack], path)


def test_a_generated_file_is_complete(tmp_path):
    stacks = ["java-gradle", "java-maven", "python", "python-flask", "node", "rust"]
    content = generate_gitignore(tmp_path, stacks)["file"]["content"]
    (tmp_path / ".gitignore").write_text(content)
    assert gitignore_analysis(tmp_path, stack_names=stacks)["coverage"] == 1
    assert content.count("# ── Java") == content.count("# ── Python") == 1


def test_patterns_are_expected_once(tmp_path):
    (tmp_path / ".gitignore").write_text("x\n")
    result = gitignore_analysis(tmp_path, stack_names=["python", "python-flask", "node"])
    patterns = [m["pattern"] for m in result["missing_patterns"]]
    assert len(patterns) == len(set(patterns))


def test_gradle_is_not_told_about_maven(tmp_path):
    (tmp_path / ".gitignore").write_text("x\n")
    result = gitignore_analysis(tmp_path, stack_names=["java-gradle"])
    patterns = {m["pattern"] for m in result["missing_patterns"]}
    assert "build/" in patterns
    assert not patterns & {"target/", "*.jar"}
