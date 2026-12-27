"""
Page links — where a link leads once its page has moved into a site.

Pages are copied from the repository into the site, and a smart folder's pages
change place and name on the way: README.md becomes index.md. A link written for
the repository is followed there, then turned into a link to the page made from
that file, or to the file on GitHub when it isn't part of the site.
"""

from __future__ import annotations

import json
import posixpath
from pathlib import Path
from urllib.parse import quote, unquote, urlparse

from .docusaurus_transforms import _relative_link

_ORIGINS_FILE = "_origins.json"
_README = ("README.md", "index.md")


class PageOrigins:
    """Records the file each page of a site was copied from."""

    def __init__(self, workspace: Path, project_root: Path) -> None:
        self._workspace = workspace
        self._project_root = project_root.resolve()
        self._sources: dict[str, str] = {}

    def add(self, page: Path, source: Path) -> None:
        try:
            origin = source.resolve().relative_to(self._project_root)
        except ValueError:
            return  # outside the project: nothing to link to
        rel = page.relative_to(self._workspace / "docs")
        self._sources[rel.as_posix()] = origin.as_posix()

    def save(self) -> None:
        """Write the record, with the names pages have now."""
        docs_dir = self._workspace / "docs"
        current = {}
        for page, source in self._sources.items():
            path = Path(page)
            if path.name == "README.md" and not (docs_dir / path).exists():
                path = path.with_name("index.md")
            if (docs_dir / path).is_file():
                current[path.as_posix()] = source
        (self._workspace / _ORIGINS_FILE).write_text(
            json.dumps(current, indent=2), encoding="utf-8",
        )


class PageLinks:
    """Resolves the relative links of a site's pages."""

    def __init__(self, workspace: Path, project_root: Path, repo_url: str) -> None:
        self._project_root = project_root
        # Links are only built for the host whose addresses we know
        self._repo_url = repo_url if urlparse(repo_url).hostname == "github.com" else ""

        origins = workspace / _ORIGINS_FILE
        self._sources: dict[str, str] = (
            json.loads(origins.read_text(encoding="utf-8")) if origins.is_file() else {}
        )
        self._pages = {source: page for page, source in self._sources.items()}
        docs_dir = workspace / "docs"
        self._site_files = {
            path.relative_to(docs_dir).as_posix() for path in docs_dir.rglob("*") if path.is_file()
        }

    def resolve(self, page: str, target: str) -> str | None:
        """New target for a relative link without its #section, or None to keep it.

        Args:
            page: Page with the link, relative to the site's docs folder.
            target: Path as written in the page, such as "../audit/README.md".
        """
        source = self._sources.get(page)
        if source is None:
            return None  # written by the builder, for the site itself

        page_dir = posixpath.dirname(page)
        path = unquote(target)
        in_repo = posixpath.normpath(posixpath.join(posixpath.dirname(source), path))

        for candidate in (in_repo, *(posixpath.join(in_repo, name) for name in _README)):
            linked = self._pages.get(candidate)
            if linked and linked.endswith(".md"):
                return quote(_relative_link(page_dir, linked[:-3] + ".mdx"))

        in_site = posixpath.normpath(posixpath.join(page_dir, path))
        if in_site in self._site_files or any(
            posixpath.join(in_site, name) in self._site_files for name in _README
        ):
            return None

        file = self._project_root / in_repo
        if not self._repo_url or in_repo.startswith("..") or not file.exists():
            return None
        kind = "tree" if file.is_dir() else "blob"
        return f"{self._repo_url.rstrip('/')}/{kind}/HEAD/{quote(in_repo)}"
