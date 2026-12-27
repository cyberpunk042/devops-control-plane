"""
`docs links` finds the broken links, all of them, and only them.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from click.testing import CliRunner

from devops_control_plane.core.services.docs_svc.ops import check_links, docs_coverage, docs_status
from devops_control_plane.main import cli


@pytest.fixture
def root(tmp_path: Path) -> Path:
    project = tmp_path / "project"
    (project / "docs").mkdir(parents=True)
    (project / "project.yml").write_text("name: x\nmodules: [{name: docs, path: docs, stack: markdown}]\n")
    (project / "guide (1).md").write_text("")
    (project / "logo.png").write_text("")
    return project


def _broken(root: Path, text: str) -> list[str]:
    (root / "docs" / "page.md").write_text(text)
    return [b["link"] for b in check_links(root, file_path="docs/page.md")["broken"]]


@pytest.mark.parametrize("link", [
    "../logo.png", '../logo.png "The logo"', "/logo.png", "../guide%20(1).md", "<../guide (1).md>",
    "../logo.png?raw=true", "https://example.com/x", "mailto:a@example.com", "vscode://file/x",
    "#", "../logo.png#top",
])
def test_links_that_work(root, link):
    assert _broken(root, f"[x]({link})") == []


@pytest.mark.parametrize("link", ["gone.md", "/docs/gone.md", "../docs/gone.md#x", "#gone"])
def test_links_that_do_not(root, link):
    assert _broken(root, f"# Title\n[x]({link})") == [link]


def test_anchors(root):
    text = """
# Setup & use
## Step 1. *Go*
## Step 1. *Go*
### See [the site](https://example.com)
<a id="Custom"></a>
[a](#setup--use) [b](#step-1-go) [c](#step-1-go-1) [d](#see-the-site) [e](#custom) [f](#step-1-go-2)
"""
    assert _broken(root, text) == ["#step-1-go-2"]


def test_code_is_not_a_link(root):
    text = """
`[x](gone.md)`
```md
[x](gone.md)
```
~~~~
```
[x](gone.md)
~~~~
# Real
[x](gone-too.md)
```sh
# not a heading
```
[y](#not-a-heading)
"""
    assert _broken(root, text) == ["gone-too.md", "#not-a-heading"]


def test_every_file_is_checked(root):
    for i in range(130):
        (root / "docs" / f"{i:03}.md").write_text(f"[x](gone-{i}.md)")
    assert check_links(root)["broken_count"] == 130


def test_links_out_of_the_project_are_listed_apart(root):
    (root.parent / "sibling").mkdir()
    (root / "README.md").write_text(
        "[a](../sibling) [b](../other/README.md) [c](file:///home/someone/x.md)",
    )
    result = check_links(root)
    assert result["ok"]
    assert [o["link"] for o in result["outside"]] == ["../other/README.md", "file:///home/someone/x.md"]

    config = ["--config", str(root / "project.yml")]
    output = CliRunner().invoke(cli, [*config, "docs", "links"]).output
    assert "All links valid" in output
    assert "2 link(s) to files outside the project, not checked (first: README.md:1)" in output


@pytest.mark.parametrize("options", [[], ["--json"]])
def test_a_missing_file_is_an_error(root, options):
    args = ["--config", str(root / "project.yml"), "docs", "links", "--file", "gone.md", *options]
    result = CliRunner().invoke(cli, args)
    assert result.exit_code == 1
    assert "File not found: gone.md" in result.output


@pytest.mark.parametrize("name", ["README.md", "readme.md", "ReadMe.MD", "Readme.rst", "README"])
def test_readme_in_any_letter_case(root, name):
    (root / name).write_text("# Hi")
    assert docs_status(root)["readme"]["path"] == name


def test_a_documentation_module_is_documented(root):
    assert docs_coverage(root)["coverage"] == 1


def test_json_is_only_json(root):
    result = CliRunner().invoke(cli, ["--config", str(root / "project.yml"), "docs", "links", "--json"])
    assert json.loads(result.output)["ok"]
