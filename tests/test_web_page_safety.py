"""Names and files of a project can't run code in the dashboard, and its buttons have a route."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from flask import Flask
from werkzeug.exceptions import MethodNotAllowed, NotFound
from werkzeug.routing import RequestRedirect

import devops_control_plane.ui.web as web
from devops_control_plane.ui.web.server import create_app

WEB = Path(web.__file__).parent
PAGES = {
    str(p.relative_to(WEB)): p.read_text(encoding="utf-8")
    for p in sorted((WEB / "templates").rglob("*.html"))
}
VALUE = r"\$\{(?:[^{}]|\{[^{}]*\})*\}"
HANDLER = re.compile(
    rf"""\bon[a-z]+\s*=\s*(?:\\?"(?:{VALUE}|[^"\\]|\\.)*?\\?"|\\?'(?:{VALUE}|[^'\\]|\\.)*?\\?')"""
)


def _line(page: str, position: int) -> int:
    return page.count("\n", 0, position) + 1


def test_strings_in_the_code_of_buttons_use_esc_js() -> None:
    """The browser undoes esc() before it runs an onclick: a quote in a name would end the string."""
    wrong = [
        f"{name}:{_line(page, handler.start())}"
        for name, page in PAGES.items()
        for handler in HANDLER.finditer(page)
        if re.search(r"""(?:\\?'(?:[\w/.:-]*)\$\{\s*|\\'(?:[\w/.:-]*)'\s*\+\s*)_?(?:tl)?[eE]sc\(""", handler[0])
    ]
    assert not wrong, f"use escJs() there: {wrong}"


def test_markdown_is_only_rendered_through_the_cleaner() -> None:
    uses = {name: page.count("marked.parse(") for name, page in PAGES.items() if "marked.parse(" in page}
    assert uses == {"templates/scripts/content/_upload.html": 1}
    assert "DOMPurify.sanitize(marked.parse(" in PAGES["templates/scripts/content/_upload.html"]


def test_scripts_of_other_sites_have_a_checksum() -> None:
    head = PAGES["templates/partials/_head.html"]
    others = re.findall(r'<script src="https://[^>]*>', head)
    assert others and all("integrity=" in tag for tag in others)


@pytest.fixture
def app(tmp_path: Path) -> Flask:
    (tmp_path / "project.yml").write_text("name: shop\n", encoding="utf-8")
    return create_app(project_root=tmp_path, mock_mode=True)


def test_the_libraries_are_served(app: Flask) -> None:
    client = app.test_client()
    for src in re.findall(r"filename='(vendor/[^']+)'", PAGES["templates/partials/_head.html"]):
        assert client.get(f"/static/{src}").status_code == 200


def test_what_the_page_calls_exists(app: Flask) -> None:
    urls = app.url_map.bind("localhost")

    def exists(path: str) -> bool:
        for method in ("GET", "POST", "PUT", "DELETE", "PATCH"):
            try:
                urls.match(path, method=method)
                return True
            except (MethodNotAllowed, RequestRedirect):
                return True
            except NotFound:
                continue
        return False

    call = re.compile(r"""\b(?:api|apiPost)\(\s*([`'])(/[^`'?#\n]+)|\bfetch\(\s*([`'])/api(/[^`'?#\n]+)""")
    missing = []
    for name, page in PAGES.items():
        for m in call.finditer(page):
            path, value, _ = ("/api" + (m[2] or m[4])).partition("${")
            known = exists(path)
            if value or path.endswith("/"):  # the rest is only known when it runs
                known = known or any(rule.rule.startswith(path) for rule in app.url_map.iter_rules())
            if not known:
                missing.append(f"{name}:{_line(page, m.start())} {path}")
    assert not missing
