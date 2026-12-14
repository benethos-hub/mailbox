"""Whatever a package serves to a browser loads nothing from another host
(CLAUDE.md, Conventions): no script, stylesheet, icon, image or font of a
CDN, a page a framework adds by itself included.

The service is asked as a visitor without a sign-in sees it: every page
it answers to a GET without parameters. The pages of the agents'
cockpit are read from their templates, and the stylesheets of both from
their folders. The templates of the UI behind the sign-in are held to it
by test_nothing_is_loaded_from_elsewhere of the service's tests.
"""

from __future__ import annotations

import re
from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from benethos_mailbox_agents.cockpit import templates as cockpit
from benethos_mailbox_service.assembly import build_services, create_app
from benethos_mailbox_service.config import Settings
from benethos_mailbox_service.web.pages import templates as ui
from benethos_mailbox_service.web.pages.routes import docs

try:
    from fastapi.routing import iter_route_contexts
except ImportError:  # An older FastAPI lists every route flat, with its path.

    def iter_route_contexts(routes: Sequence[Any]) -> Iterator[Any]:
        return iter(routes)


# What a page loads: an element's src, srcset or href, and in a
# stylesheet an @import or a url(), each to another host.
LOADED = re.compile(r"\b(?:src|href|srcset)=[\"'](?:https?:)?//", re.I)
IMPORTED = re.compile(r"@import|url\(\s*[\"']?(?:https?:)?//", re.I)


def _open_pages() -> dict[str, str]:
    """Every page of the service a visitor without a sign-in gets, by its
    path: the routes without a parameter that answer a GET with HTML, those
    of included routers and those a framework adds by itself among them."""
    # Every page asked counts against the limit of a client address.
    settings = Settings(storage="memory", rate_limit_anonymous_per_minute=10_000)
    app = create_app(settings, build_services(settings))
    client = TestClient(app)
    paths = {
        route.path
        for route in iter_route_contexts(app.routes)
        if "GET" in (getattr(route, "methods", None) or set())
    }
    pages = {}
    for path in sorted(paths):
        if "{" in path:
            continue
        answer = client.get(path, follow_redirects=False)
        if answer.headers.get("content-type", "").startswith("text/html"):
            pages[path] = answer.text
    return pages


def _stylesheets(*folders: Path) -> dict[str, str]:
    return {
        path.name: path.read_text("utf-8")
        for folder in folders
        for path in folder.rglob("*.css")
    }


def test_no_open_page_of_the_service_loads_from_another_host() -> None:
    pages = _open_pages()
    # The API documentation asks for a sign-in, and its page names no
    # address at all (test_ui_docs.py).
    assert "/ui/login" in pages
    assert "/ui/docs" not in pages
    assert [path for path, html in pages.items() if LOADED.search(html)] == []


def test_no_stylesheet_of_the_service_imports_from_another_host() -> None:
    sheets = _stylesheets(ui.STATIC_DIR, docs.FILES_DIR)
    assert "swagger-ui.css" in sheets
    assert [name for name, css in sheets.items() if IMPORTED.search(css)] == []


def test_no_page_of_the_cockpit_loads_from_another_host() -> None:
    found = [
        page.name
        for page in cockpit.TEMPLATE_DIR.rglob("*.html")
        if LOADED.search(page.read_text("utf-8"))
    ]
    found += [
        name
        for name, css in _stylesheets(cockpit.STATIC_DIR).items()
        if IMPORTED.search(css)
    ]
    assert found == []


def test_the_rule_sees_a_page_and_a_stylesheet_of_a_cdn() -> None:
    assert LOADED.search('<script src="https://cdn.example.org/x.js"></script>')
    assert LOADED.search("<link rel='icon' href='//cdn.example.org/i.png'>")
    assert not LOADED.search('<script src="/docs/static/docs.js"></script>')
    assert IMPORTED.search("a { background: url(https://cdn.example.org/a.png) }")
    assert not IMPORTED.search('a { background: url("data:image/svg+xml,x") }')
