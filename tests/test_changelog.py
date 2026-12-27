"""CHANGELOG.md, whoever wrote it, and releases."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest
from click.testing import CliRunner, Result
from flask.testing import FlaskClient

from devops_control_plane.core.services.changelog import engine, release
from devops_control_plane.core.services.changelog.engine import ChangelogError
from devops_control_plane.main import cli
from devops_control_plane.ui.cli.changelog import TYPES
from devops_control_plane.ui.web.server import create_app

KEEP = """\
# Changelog

Written by hand.

## [Unreleased]

Thanks to everyone who helped.

### Added
- `shop init` creates the shop from what it finds, without the dashboard, and never
  replaces one

### Fixed
- It's faster
  - for small orders
  - for large ones

## [1.1.0] - 2026-02-03

### Added
- Invoices

## Older versions

- not recorded

[Unreleased]: https://example.com/shop/compare/v1.1.0...HEAD
[1.1.0]: https://example.com/shop/compare/v1.0.0...v1.1.0
"""
PLAIN = """\
# Changelog

## [2.0.1](https://example.com/shop/compare/v2.0.0...v2.0.1) (2026-01-02)


### Bug Fixes

* **cart:** keep the order

## 2.0.0 (2026-01-01)
"""
EMOJI = """\
# Changelog

## [Unreleased]

### 🐛 Bug Fixes
- one

## [0.1.0] - 2026-01-01

### ✨ Features
- first
"""


@pytest.fixture()
def root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = tmp_path / "shop"
    root.mkdir()
    (root / "project.yml").write_text("name: shop\nmodules: []\n")
    monkeypatch.chdir(root)
    for who in ("AUTHOR", "COMMITTER"):
        monkeypatch.setenv(f"GIT_{who}_NAME", "Test")
        monkeypatch.setenv(f"GIT_{who}_EMAIL", "test@example.com")
    return root


def _write(root: Path, text: str) -> Path:
    path = root / "CHANGELOG.md"
    path.write_text(text, encoding="utf-8")
    return path


def _git(*args: str) -> str:
    return subprocess.run(["git", *args], check=True, capture_output=True, text=True).stdout.strip()


def _cli(*args: str, answer: str = "") -> Result:
    return CliRunner().invoke(cli, ["changelog", *args], input=answer)


@pytest.fixture()
def client(root: Path) -> FlaskClient:
    return create_app(project_root=root).test_client()


# ── Entries ─────────────────────────────────────────────────────────


def test_only_the_lines_concerned_change(root: Path) -> None:
    path = _write(root, KEEP)
    engine.add_entry(root, "fix", "The total")
    assert path.read_text() == KEEP.replace("  - for large ones\n", "  - for large ones\n- The total\n")

    engine.remove_entry(root, "The total")
    assert path.read_text() == KEEP

    # A new heading goes at its place, and the entry is wrapped as the others are
    engine.add_entry(root, "security", "A password " + "word " * 20)
    section = path.read_text().split("### Security\n")[1].split("\n\n")[0]
    assert path.read_text().index("### Fixed") < path.read_text().index("### Security")
    assert [line[:2] for line in section.split("\n")] == ["- ", "  "]
    engine.remove_entry(root, " ".join(section.split())[2:])
    assert path.read_text() == KEEP


@pytest.mark.parametrize(("text", "heading", "bullet"), [
    (KEEP, "Added", "-"),
    (PLAIN, "Features", "*"),
    (EMOJI, "✨ Features", "-"),
    ("", "✨ Features", "-"),
])
def test_an_entry_follows_the_style_of_the_file(root: Path, text: str, heading: str, bullet: str) -> None:
    path = _write(root, text)
    assert engine.add_entry(root, "feat", "New")["heading"] == heading
    written = path.read_text()
    assert f"\n{bullet} New\n" in written
    changelog = engine.load_changelog(root)
    assert changelog and changelog.unreleased
    assert "New" in [e.text for e in changelog.unreleased.entries]
    # Nothing that was there is gone
    assert not [line for line in text.splitlines() if line not in written.splitlines()]
    # The same thing isn't said twice, for example when a commit is tried again
    assert engine.add_entry(root, "feat", "New")["added"] is False
    assert path.read_text() == written


def test_an_entry_of_several_lines_is_edited_whole(root: Path) -> None:
    path = _write(root, KEEP)
    changelog = engine.load_changelog(root)
    assert changelog and changelog.unreleased
    first, second = (e.text for e in changelog.unreleased.entries)
    assert first.endswith("and never replaces one")
    assert second == "It's faster\n- for small orders\n- for large ones"
    engine.edit_entry(root, first, "Short")
    engine.edit_entry(root, second, second.replace("large", "huge"))
    text = path.read_text()
    assert "- Short\n\n### Fixed" in text
    assert "- It's faster\n  - for small orders\n  - for huge ones\n" in text
    assert "Thanks to everyone" in text


def test_text_under_a_heading_stays_with_it(root: Path) -> None:
    path = _write(root, "# C\n\n## Unreleased\n\n### Fixed\n\nThese matter:\n\n- one\n\n## 1.0.0\n")
    engine.remove_entry(root, "one")
    assert "### Fixed\n\nThese matter:\n" in path.read_text()


def test_code_isnt_read_as_headings(root: Path) -> None:
    text = "# C\n\n## [Unreleased]\n\n### Added\n- a command:\n  ```\n  ## [9.9.9]\n  - no\n  ```\n\n## [1.0.0]\n"
    path = _write(root, text)
    engine.add_entry(root, "feat", "two")
    assert path.read_text() == text.replace("  ```\n\n", "  ```\n- two\n\n")


def test_windows_line_endings_stay(root: Path) -> None:
    path = root / "CHANGELOG.md"
    path.write_bytes(EMOJI.replace("\n", "\r\n").encode())
    engine.add_entry(root, "fix", "two")
    assert path.read_bytes().decode() == EMOJI.replace("- one\n", "- one\n- two\n").replace("\n", "\r\n")


def test_a_change_that_cant_be_made_leaves_the_file(root: Path) -> None:
    path = _write(root, KEEP)
    for change in (
        lambda: engine.edit_entry(root, "Invoices", "no"),  # already released
        lambda: engine.remove_entry(root, "nope"),
        lambda: engine.add_entry(root, "fix", "  "),
        lambda: engine.create_changelog(root, "new"),
    ):
        with pytest.raises(ChangelogError):
            change()
    assert path.read_text() == KEEP


# ── Releases ────────────────────────────────────────────────────────


def test_release_text() -> None:
    text = engine.release_text(engine.parse_changelog(KEEP), "1.2.0", date="2026-03-04")
    assert "## [Unreleased]\n\n## [1.2.0] - 2026-03-04\n\nThanks" in text
    assert "[Unreleased]: https://example.com/shop/compare/v1.2.0...HEAD\n" in text
    assert "[1.2.0]: https://example.com/shop/compare/v1.1.0...v1.2.0\n" in text
    # The heading is written as the others
    plain = "# C\n\n## Unreleased\n\n- a\n\n## v1.0.0 (2026-01-01)\n\n- b\n"
    assert "\n## v1.1.0 (2026-03-04)\n" in engine.release_text(
        engine.parse_changelog(plain), "1.1.0", date="2026-03-04",
    )
    for version, source in (("1.1.0", KEEP), ("3.0.0", PLAIN)):  # exists, nothing to release
        with pytest.raises(ChangelogError):
            engine.release_text(engine.parse_changelog(source), version)


@pytest.mark.parametrize(("current", "entries", "expected"), [
    ("1.4.0", "### Fixed\n- a", "1.4.1"),
    ("1.4.0", "### Added\n- a", "1.5.0"),
    ("1.4.0", "### Fixed\n- a ⚠️ **BREAKING**", "2.0.0"),
    ("0.4.0", "### Fixed\n- a ⚠️ **BREAKING**", "0.5.0"),
    ("0.2.0b4", "### Added\n- a", "0.2.0b5"),
    ("1.0.0-rc.9", "### Added\n- a", "1.0.0-rc.10"),
])
def test_suggested_version(root: Path, current: str, entries: str, expected: str) -> None:
    (root / "pyproject.toml").write_text(f'[project]\nname = "shop"\nversion = "{current}"\n')
    _write(root, f"# C\n\n## [Unreleased]\n\n{entries}\n\n## [{current}] - 2026-01-01\n\n- x\n")
    assert release.suggest_version(root, engine.load_changelog(root))[0] == expected
    # A version that was never released comes first
    _write(root, f"# C\n\n## [Unreleased]\n\n{entries}\n")
    assert release.suggest_version(root, engine.load_changelog(root)) == (current, "not released yet")


def _repository(root: Path) -> None:
    (root / "shop").mkdir()
    (root / "shop" / "__init__.py").write_text('"""Shop."""\n__version__ = "1.1.0"\n')
    (root / "pyproject.toml").write_text(
        '[tool.other]\nversion = "7"\n\n[project]\nname = "shop"\nversion = "1.1.0"  # here\n'
    )
    (root / "package.json").write_text('{\n    "name": "shop",\n    "version": "1.1.0"\n}\n')
    (root / "package-lock.json").write_text(json.dumps({
        "name": "shop", "version": "1.1.0",
        "packages": {"": {"version": "1.1.0"}, "node_modules/x": {"version": "1.1.0"}},
    }, indent=2) + "\n")
    (root / "Cargo.toml").write_text('[package]\nname = "shop"\nversion = "1.1.0"\n\n[dependencies]\nx = "1"\n')
    (root / "Cargo.lock").write_text(
        '[[package]]\nname = "x"\nversion = "1.1.0"\nsource = "registry"\n\n'
        '[[package]]\nname = "shop"\nversion = "1.1.0"\n'
    )
    _write(root, KEEP)
    _git("init", "-q")
    _git("add", "-A")
    _git("commit", "-qm", "start")


def test_release(root: Path) -> None:
    _repository(root)
    _cli("add", "Refunds")
    (root / "notes.txt").write_text("not for this release")
    _git("add", "notes.txt")

    preview = _cli("release", "--dry-run")
    assert "Release 1.2.0  (now 1.1.0)" in preview.output
    assert '+version = "1.2.0"  # here' in preview.output
    assert _git("tag") == "" and "1.1.0" in (root / "Cargo.toml").read_text()

    assert _cli("release", answer="n\n").exit_code == 1
    result = _cli("release", "v1.2.0", "--date", "2026-03-04", answer="y\n")
    assert result.exit_code == 0, result.output
    assert "git push origin v1.2.0" in result.output

    # Only what is part of the release is in the commit, and the tag names it
    assert sorted(_git("show", "--name-only", "--format=").split()) == [
        "CHANGELOG.md", "Cargo.lock", "Cargo.toml", "package-lock.json", "package.json",
        "pyproject.toml", "shop/__init__.py",
    ]
    assert _git("log", "-1", "--format=%s") == "chore(release): v1.2.0"
    assert _git("rev-parse", "v1.2.0^{commit}") == _git("rev-parse", "HEAD")
    assert _git("status", "--porcelain") == "A  notes.txt"

    assert (root / "pyproject.toml").read_text().startswith('[tool.other]\nversion = "7"\n')
    assert '__version__ = "1.2.0"' in (root / "shop" / "__init__.py").read_text()
    lock = json.loads((root / "package-lock.json").read_text())
    assert (lock["version"], lock["packages"]["node_modules/x"]["version"]) == ("1.2.0", "1.1.0")
    assert '\n    "version": "1.2.0"\n' in (root / "package.json").read_text()
    assert (root / "Cargo.lock").read_text().count("1.2.0") == 1
    assert "Refunds" in _cli("show", "1.2.0").output


def test_a_release_that_cant_be_made_changes_nothing(root: Path) -> None:
    _repository(root)
    before = {p: p.read_text() for p in root.iterdir() if p.is_file()}
    head = _git("rev-parse", "HEAD")
    _git("tag", "v1.2.0")
    for args, reason in (
        (["1.2.0"], "already exists"),
        (["1.1.0"], "already has the version"),
        (["next"], "Not a version"),
        (["1.3.0b1"], "npm doesn't accept"),
        (["1.3.0", "--date", "tomorrow"], "Not a date"),
    ):
        result = _cli("release", *args, "--yes")
        assert (result.exit_code, reason in result.output) == (1, True), result.output

    # A hook that refuses the commit
    hook = root / ".git" / "hooks" / "pre-commit"
    hook.parent.mkdir(exist_ok=True)
    hook.write_text("#!/bin/sh\necho 'no release on Friday' >&2\nexit 1\n")
    hook.chmod(0o755)
    result = _cli("release", "1.3.0", "--yes")
    assert result.exit_code == 1 and "no release on Friday" in result.output

    assert {p: p.read_text() for p in root.iterdir() if p.is_file()} == before
    assert (_git("rev-parse", "HEAD"), _git("tag"), _git("status", "--porcelain")) == (head, "v1.2.0", "")

    # Work in progress in a version file would go in the release
    (root / "Cargo.toml").write_text((root / "Cargo.toml").read_text() + 'y = "2"\n')
    assert "Commit your changes first" in _cli("release", "1.3.0", "--yes").output


def test_release_without_git(root: Path) -> None:
    path = _write(root, KEEP)
    assert "isn't a git repository" in _cli("release", "1.2.0", "--yes").output
    assert path.read_text() == KEEP
    result = _cli("release", "1.2.0", "--yes", "--no-commit")
    assert result.exit_code == 0 and "## [1.2.0]" in path.read_text()


# ── From git, and the other places that write a changelog ───────────


def test_init_has_a_section_for_each_version(root: Path) -> None:
    _git("init", "-q")
    for message, tag in (("feat: one", "v0.1.0"), ("fix(cart)!: two", ""), ("three", "")):
        _git("commit", "-q", "--allow-empty", "-m", message)
        if tag:
            _git("tag", tag)
    assert not (root / "CHANGELOG.md").exists() and "## [0.1.0]" in _cli("init", "--dry-run").output
    assert not (root / "CHANGELOG.md").exists()
    assert _cli("init").exit_code == 0
    text = (root / "CHANGELOG.md").read_text()
    unreleased, first = text.split("## [Unreleased]")[1].split("## [0.1.0]")
    assert "- **cart:** two ⚠️ **BREAKING**" in unreleased and "- three" in unreleased
    assert "- one" in first
    assert "already a CHANGELOG.md" in _cli("init").output


def test_docs_generate_doesnt_replace_a_changelog(root: Path) -> None:
    _git("init", "-q")
    _git("commit", "-q", "--allow-empty", "-m", "feat: one")
    path = _write(root, KEEP)
    result = CliRunner().invoke(cli, ["docs", "generate", "changelog", "--write"])
    assert result.exit_code == 1 and path.read_text() == KEEP
    path.unlink()
    for _ in range(2):  # its own file can be written again
        assert CliRunner().invoke(cli, ["docs", "generate", "changelog", "--write"]).exit_code == 0


def test_cli_entries(root: Path) -> None:
    path = _write(root, KEEP)
    assert "Added under Fixed" in _cli("add", "The total", "-t", "fix").output
    assert "Already there" in _cli("add", "The total", "-t", "fix").output
    assert "Several entries" in _cli("remove", "the").output
    assert "Removed: The total" in _cli("remove", "TOTAL").output
    assert path.read_text() == KEEP
    shown = _cli("show").output
    assert "Next version" in shown and "Thanks to everyone" in shown
    data = json.loads(_cli("show", "--json").output)
    assert [g["label"] for g in data["groups"]] == ["Added", "Fixed"]
    assert "1.1.0            2026-02-03   1 entry" in _cli("show", "--all").output
    assert _cli("show", "9.9").exit_code == 1
    # Every type has a heading of its own
    assert "Other Changes" not in {h for h in engine.headings(None).values()}
    assert set(TYPES) <= set(engine.headings(None))


# ── Dashboard ───────────────────────────────────────────────────────


def test_dashboard_entries(root: Path, client: FlaskClient) -> None:
    path = _write(root, KEEP)
    data = client.get("/api/changelog").get_json()
    assert data["unreleased"]["entry_count"] == 2 and data["headings"]["feat"] == "Added"
    text = data["unreleased"]["groups"][1]["items"][0]["text"]

    entry = "/api/changelog/entry"
    assert client.post(entry, json={"section": "fix", "text": "x", "breaking": True}).get_json()["added"]
    assert "- x ⚠️ **BREAKING**\n" in path.read_text()
    assert client.delete(entry, json={"text": "x ⚠️ **BREAKING**"}).status_code == 200
    assert path.read_text() == KEEP
    assert client.put(entry, json={"old_text": text, "new_text": "It's fast"}).status_code == 200
    assert "\n- It's fast\n" in path.read_text()
    for method, body in (("post", {"section": "fix"}), ("put", {"old_text": "?", "new_text": "a"}), ("delete", {})):
        response = getattr(client, method)(entry, json=body)
        assert response.status_code == 400 and response.get_json()["error"]
    assert client.post("/api/changelog/bootstrap", json={"save": True}).status_code == 400


def test_dashboard_commit(root: Path, client: FlaskClient) -> None:
    _repository(root)
    (root / "a.txt").write_text("a")
    done = client.post("/api/git/commit", json={"message": "feat(cart): refunds", "files": ["a.txt"]}).get_json()
    assert done["changelog_updated"] is True
    before = (root / "CHANGELOG.md").read_text()
    assert before == KEEP.replace("  replaces one\n", "  replaces one\n- **cart:** refunds\n")
    assert _git("status", "--porcelain") == ""

    (root / "b.txt").write_text("b")
    client.post("/api/git/commit", json={"message": "chore: b", "files": ["b.txt"], "skip_changelog": True})
    assert (root / "CHANGELOG.md").read_text() == before


def test_dashboard_release(root: Path, client: FlaskClient) -> None:
    _repository(root)
    refused = client.post("/api/changelog/release", json={"version": "1.1.0"})
    assert refused.status_code == 400 and "already" in refused.get_json()["error"]
    done = client.post("/api/changelog/release", json={"version": "1.2.0"}).get_json()
    assert done["tag"] == "v1.2.0" == _git("tag")
    # The notes of the GitHub release are those of the changelog
    notes = client.get("/api/artifacts/shop/release-notes").get_json()["notes"]
    assert notes.startswith("Thanks to everyone") and "### Fixed" in notes


def test_dashboard_readme_is_written_once(root: Path, client: FlaskClient) -> None:
    url = "/api/docs/generate/readme"
    assert client.post(url, json={"write": True}).status_code == 200
    text = (root / "README.md").read_text()
    refused = client.post(url, json={"write": True})
    assert refused.status_code == 400 and "already exists" in refused.get_json()["error"]
    assert (root / "README.md").read_text() == text
