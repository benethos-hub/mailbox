"""The documentation page /docs: the service's own, from its own copy of
Swagger UI, open without a sign-in, and naming no other host."""

from __future__ import annotations

import re
from html.parser import HTMLParser
from pathlib import Path

from fastapi.testclient import TestClient

from benethos_mailbox_service.web.api import docs

ADDRESS = re.compile(r"https?://", re.I)


def test_the_page_is_open_and_names_no_other_host(app_client: TestClient) -> None:
    page = app_client.get("/docs")
    assert page.status_code == 200
    assert page.headers["content-type"].startswith("text/html")
    assert not ADDRESS.search(page.text), page.text


class _Scripts(HTMLParser):
    """The script elements of a page: the source each names, and the text
    between its tags."""

    def __init__(self) -> None:
        super().__init__()
        self.found: list[tuple[str | None, str]] = []
        self._inside = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "script":
            self.found.append((dict(attrs).get("src"), ""))
            self._inside = True

    def handle_endtag(self, tag: str) -> None:
        if tag == "script":
            self._inside = False

    def handle_data(self, data: str) -> None:
        if self._inside:
            source, text = self.found[-1]
            self.found[-1] = (source, text + data)


def test_the_page_runs_no_inline_script(app_client: TestClient) -> None:
    scripts = _Scripts()
    scripts.feed(app_client.get("/docs").text)
    assert len(scripts.found) == 2
    assert all(source and not text.strip() for source, text in scripts.found)


def test_the_page_allows_script_from_the_service_alone(app_client: TestClient) -> None:
    policy = app_client.get("/docs").headers["content-security-policy"]
    rules = dict(rule.strip().split(" ", 1) for rule in policy.split(";"))
    assert rules["script-src"] == "'self'"
    assert rules["default-src"] == "'self'"
    assert rules["frame-ancestors"] == "'none'"
    assert "unsafe" not in policy


def test_every_file_the_page_names_is_served(app_client: TestClient) -> None:
    page = app_client.get("/docs").text
    named = re.findall(r'(?:src|href)="(/[^"]+)"', page)
    assert len(named) == 4
    assert all(app_client.get(path).status_code == 200 for path in named), named


def test_the_frameworks_redirect_of_the_page_is_gone(app_client: TestClient) -> None:
    assert app_client.get("/docs/oauth2-redirect").status_code == 404


def test_there_is_no_second_documentation_page(app_client: TestClient) -> None:
    answer = app_client.get("/redoc")
    assert answer.status_code == 404
    assert answer.json()["error"]["code"] == "not_found"


def test_the_page_starts_swagger_ui_without_a_validator() -> None:
    start = (docs.STATIC_DIR / "docs.js").read_text("utf-8")
    assert "validatorUrl: null" in start
    assert not ADDRESS.search(start)


def test_the_copy_lies_beside_its_licence() -> None:
    copy = Path(docs.STATIC_DIR) / "vendor" / "swagger-ui"
    assert {path.name for path in copy.iterdir()} >= {
        "LICENSE",
        "NOTICE",
        "README.md",
        "swagger-ui-bundle.js",
        "swagger-ui-bundle.js.LICENSE.txt",
        "swagger-ui.css",
    }
