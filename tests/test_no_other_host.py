"""Whatever a package serves to a browser loads nothing from another host
(CLAUDE.md, Conventions): no script, stylesheet, icon, image or font of a
CDN, a page a framework adds by itself included.

The service is asked as a visitor without a sign-in sees it: every page
it answers to a GET without parameters. The pages of the UI behind the
sign-in and those of the agents' cockpit are read from their templates,
and the stylesheets of both from their folders.
"""

from __future__ import annotations

import re
from collections.abc import Iterator, Sequence
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

import pytest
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


# An address on another host, at the start of a value.
ELSEWHERE = re.compile(r"\s*(?:https?:)?//", re.I)
# In a stylesheet an @import, or an address in url(), image-set() or
# another function.
IMPORTED = re.compile(r"@import|\(\s*[\"']?(?:https?:)?//", re.I)
# What an element loads by, and links alone where a person follows them.
LOADING = frozenset(
    {"src", "srcset", "imagesrcset", "href", "xlink:href", "data", "poster"}
    | {"background", "manifest", "action", "formaction", "ping"}
    | {"hx-get", "hx-post", "hx-put", "hx-patch", "hx-delete"}
)
# In a script any address: it may fetch it or import from it.
NAMED = re.compile(r"https?://|[\"'`]//[A-Za-z0-9]", re.I)
FOLLOWED = frozenset({"a", "area"})


class _Loads(HTMLParser):
    """What a page loads from another host, each as element and address."""

    def __init__(self) -> None:
        super().__init__()
        self.found: list[str] = []
        # The element whose text is code: a style or a script.
        self._code = ""

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self._code = tag if tag in ("style", "script") else ""
        given = {name: value or "" for name, value in attrs}
        for name, value in given.items():
            loads = name in LOADING and not (name == "href" and tag in FOLLOWED)
            several = value.split(",") if name.endswith("srcset") else [value]
            if loads and any(ELSEWHERE.match(one) for one in several):
                self.found.append(f"{tag} {name}")
            if name == "style" and IMPORTED.search(value):
                self.found.append(f"{tag} style")
        if tag == "meta" and given.get("http-equiv", "").lower() == "refresh":
            _, _, address = given.get("content", "").partition("=")
            if ELSEWHERE.match(address.strip("\"' ")):
                self.found.append("meta refresh")

    handle_startendtag = handle_starttag

    def handle_endtag(self, tag: str) -> None:
        self._code = ""

    def handle_data(self, data: str) -> None:
        loads = {"style": IMPORTED, "script": NAMED}.get(self._code)
        if loads is not None and loads.search(data):
            self.found.append(self._code)


def loaded(html: str) -> list[str]:
    parser = _Loads()
    parser.feed(html)
    parser.close()
    return parser.found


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
    assert [path for path, html in pages.items() if loaded(html)] == []


def test_no_stylesheet_of_the_service_imports_from_another_host() -> None:
    sheets = _stylesheets(ui.STATIC_DIR, docs.FILES_DIR)
    assert "swagger-ui.css" in sheets
    assert [name for name, css in sheets.items() if IMPORTED.search(css)] == []


def test_no_template_of_the_ui_loads_from_another_host() -> None:
    pages = {p.name: p.read_text("utf-8") for p in ui.TEMPLATE_DIR.rglob("*.html")}
    assert {"base.html", "user.html"} <= set(pages)
    assert [name for name, html in pages.items() if loaded(html)] == []


def test_no_page_of_the_cockpit_loads_from_another_host() -> None:
    found = [
        page.name
        for page in cockpit.TEMPLATE_DIR.rglob("*.html")
        if loaded(page.read_text("utf-8"))
    ]
    found += [
        name
        for name, css in _stylesheets(cockpit.STATIC_DIR).items()
        if IMPORTED.search(css)
    ]
    assert found == []


def test_no_script_of_ours_names_another_host() -> None:
    """A script may fetch or import. The bundle of Swagger UI is left out:
    it names the addresses of the standards it follows."""
    scripts = [
        path
        for path in [*ui.STATIC_DIR.rglob("*.js"), *docs.FILES_DIR.rglob("*.js")]
        if path.name != "swagger-ui-bundle.js"
    ]
    assert len(scripts) > 5
    assert [p.name for p in scripts if NAMED.search(p.read_text("utf-8"))] == []


@pytest.mark.parametrize(
    "page",
    [
        '<script src="https://cdn.example.org/x.js"></script>',
        "<link rel='icon' href='//cdn.example.org/i.png'>",
        "<script src=https://cdn.example.org/x.js></script>",
        '<img src = " HTTPS://cdn.example.org/x.png">',
        '<img srcset="/a.png 1x, https://cdn.example.org/a.png 2x">',
        "<style>@import '/x.css'; a { color: red }</style>",
        '<p style="background: url(//cdn.example.org/a.png)">',
        '<object data="https://cdn.example.org/x.svg"></object>',
        '<video poster="https://cdn.example.org/x.png"></video>',
        '<svg><image href="https://cdn.example.org/x.png"/></svg>',
        '<meta http-equiv="refresh" content="0; url=https://cdn.example.org/">',
        '<script type="module">import x from "https://cdn.example.org/x.js";</script>',
        '<script>fetch("//cdn.example.org/x")</script>',
        '<script type="importmap">{"imports":{"x":"https://cdn.example.org/"}}</script>',
        '<div hx-get="https://cdn.example.org/part" hx-trigger="load"></div>',
        '<a href="/x" ping="https://cdn.example.org/seen">x</a>',
    ],
)
def test_the_rule_sees_a_load_however_it_is_written(page: str) -> None:
    assert loaded(page)


def test_the_rule_leaves_a_link_and_a_value_alone() -> None:
    assert not loaded('<script src="/docs/static/docs.js"></script>')
    assert not loaded('<a href="https://example.org/">to read</a>')
    assert not loaded('<script>go("/ui/part")</script><p>See https://example.org/</p>')
    assert not loaded('<input value="https://example.org/" placeholder="https://x">')


def test_the_rule_sees_a_stylesheet_of_a_cdn() -> None:
    assert IMPORTED.search("a { background: url(https://cdn.example.org/a.png) }")
    assert IMPORTED.search('a { background: image-set("//cdn.example.org/a.png" 1x) }')
    assert not IMPORTED.search('a { background: url("data:image/svg+xml,x") }')
