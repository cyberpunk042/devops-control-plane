"""Linking file names in a page leaves the links that are already there."""

from __future__ import annotations

from pathlib import Path

import pytest

from devops_control_plane.core.services.pages_builders.docusaurus_transforms import (
    inject_crossref_links,
    rewrite_links,
)


@pytest.fixture()
def docs(tmp_path: Path) -> Path:
    for name in ("VAULT", "README", "index", "audit/index"):
        page = tmp_path / f"{name}.mdx"
        page.parent.mkdir(exist_ok=True)
        page.write_text("x")
    return tmp_path


def _link(docs: Path, content: str) -> str:
    refs = [
        {"text": t, "resolved_path": f"docs/{t}", "resolved": True}
        for t in ("README.md", "VAULT.md", "audit/README.md")
    ]
    return inject_crossref_links(content, refs, docs, "index.mdx", source_prefix="docs")


@pytest.mark.parametrize("line", [
    "See [VAULT.md](VAULT.mdx).",
    "See [VAULT.md](VAULT.mdx#environments).",
    "See [`VAULT.md`](VAULT.mdx).",
    "See [the VAULT.md guide](VAULT.mdx).",
    "See [the guide](VAULT.md).",
    "See [the `VAULT.md` guide](VAULT.mdx) and `VAULT.md`.",
    "[![VAULT.md](VAULT.md.png)](VAULT.mdx)",
    "end of a link](VAULT.mdx) that began on the line above",
    "[vault]: VAULT.md",
    "https://example.com/docs/VAULT.md",
    '<a href="VAULT.md">guide</a>',
    "MYVAULT.md and VAULT.mdx are other files",
])
def test_left_as_it_is(docs: Path, line: str) -> None:
    assert _link(docs, line) == line


def test_plain_file_names_are_linked(docs: Path) -> None:
    linked = _link(docs, "Read VAULT.md, then [VAULT.md](VAULT.mdx) and (VAULT.md).")

    assert linked.count("[`VAULT.md`](") == 2
    assert "[VAULT.md](VAULT.mdx)" in linked


def test_the_longest_name_wins(docs: Path) -> None:
    linked = _link(docs, "Read audit/README.md.")

    assert linked.startswith("Read [`audit/README.md`](")
    assert linked.count("](") == 1


@pytest.mark.parametrize(("url", "expected"), [
    ("VAULT.md", "VAULT.mdx"),
    ("VAULT.md#environments", "VAULT.mdx#environments"),
    ("../audit/README.md#scores", "../audit/README.mdx#scores"),
    ("#environments", "#environments"),
    ("notes.txt#a.md", "notes.txt#a.md"),
    ("https://example.com/VAULT.md#a", "https://example.com/VAULT.md#a"),
])
def test_links_follow_the_page_to_its_new_name(url: str, expected: str) -> None:
    assert rewrite_links(f"[guide]({url})", "", "") == f"[guide]({expected})"
