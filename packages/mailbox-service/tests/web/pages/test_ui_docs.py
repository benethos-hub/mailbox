"""The API documentation at /ui/docs: the service's own page, from its
own copy of Swagger UI, for whoever is signed in, and naming no other
host. The page, its document and its files lead to the sign-in without a
session."""

from __future__ import annotations

import json
import re
from html.parser import HTMLParser
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from benethos_mailbox_service.assembly import Services, create_app
from benethos_mailbox_service.assembly.web import openapi_json
from benethos_mailbox_service.config import Settings
from benethos_mailbox_service.web.pages.routes import docs

from ...conftest import browser_user
from ...ui_helpers import sign_in

ADDRESS = re.compile(r"https?://", re.I)
PAGE = "/ui/docs"
DOCUMENT = "/ui/openapi.json"
FILE = "/ui/docs/static/docs.js"


@pytest.fixture
def anyone(settings: Settings, services: Services) -> TestClient:
    """A browser without a session."""
    return TestClient(create_app(settings, services))


@pytest.mark.parametrize("path", [PAGE, DOCUMENT, FILE])
def test_without_a_session_each_leads_to_the_sign_in(
    anyone: TestClient, path: str
) -> None:
    answer = anyone.get(path, follow_redirects=False)
    assert answer.status_code == 303
    assert answer.headers["location"] == f"/ui/login?next={path}"


def test_any_signed_in_user_reads_the_page_and_its_document(
    anyone: TestClient, services: Services
) -> None:
    sign_in(anyone, *browser_user(services))
    page = anyone.get(PAGE)
    assert page.status_code == 200
    assert page.headers["content-type"].startswith("text/html")
    assert f'data-openapi="{DOCUMENT}"' in page.text
    document = anyone.get(DOCUMENT)
    assert document.status_code == 200
    assert document.json() == json.loads(openapi_json())
    assert anyone.get(FILE).status_code == 200


def test_the_page_names_no_other_host(ui: TestClient) -> None:
    page = ui.get(PAGE)
    assert page.status_code == 200
    assert not ADDRESS.search(page.text), page.text


@pytest.mark.parametrize(
    "path",
    [
        "/ui/docs/static/../routes/docs.py",
        "/ui/docs/static/%2e%2e/routes/docs.py",
        "/ui/docs/static/..%2f..%2fsession.py",
        "/ui/docs/static/vendor/../../templates.py",
    ],
)
def test_no_file_outside_the_folder_is_served(ui: TestClient, path: str) -> None:
    answer = ui.get(path)
    assert answer.status_code == 404
    assert "def " not in answer.text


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


def test_the_page_runs_no_inline_script(ui: TestClient) -> None:
    scripts = _Scripts()
    scripts.feed(ui.get(PAGE).text)
    assert len(scripts.found) == 2
    assert all(source and not text.strip() for source, text in scripts.found)


def test_the_page_allows_script_from_the_service_alone(ui: TestClient) -> None:
    answer = ui.get(PAGE)
    assert answer.headers.get_list("content-security-policy") == [docs.POLICY]
    policy = answer.headers["content-security-policy"]
    rules = dict(rule.strip().split(" ", 1) for rule in policy.split(";"))
    assert rules["script-src"] == "'self'"
    assert rules["default-src"] == "'self'"
    assert rules["frame-ancestors"] == "'none'"
    assert "unsafe" not in policy


def test_every_file_the_page_names_is_served(ui: TestClient) -> None:
    page = ui.get(PAGE).text
    # What the page loads: its scripts, stylesheets and images, not its links.
    named = re.findall(r'<(?:script|link|img)[^>]* (?:src|href)="(/[^"]+)"', page)
    assert len(named) == 6
    assert all(ui.get(path).status_code == 200 for path in named), named


def test_its_files_are_kept_and_asked_again(ui: TestClient) -> None:
    answer = ui.get(FILE)
    assert answer.headers["cache-control"] == "no-cache"
    again = ui.get(FILE, headers={"if-none-match": answer.headers["etag"]})
    assert again.status_code == 304


def test_the_page_starts_swagger_ui_without_a_validator() -> None:
    start = (docs.FILES_DIR / "docs.js").read_text("utf-8")
    assert "validatorUrl: null" in start
    assert not ADDRESS.search(start)


def test_the_copy_lies_beside_its_licence() -> None:
    copy = Path(docs.FILES_DIR) / "vendor" / "swagger-ui"
    assert {path.name for path in copy.iterdir()} >= {
        "LICENSE",
        "NOTICE",
        "README.md",
        "swagger-ui-bundle.js",
        "swagger-ui-bundle.js.LICENSE.txt",
        "swagger-ui.css",
    }


def test_the_page_has_a_way_back_and_names_the_token(
    anyone: TestClient, services: Services
) -> None:
    name, password = browser_user(services)
    sign_in(anyone, name, password)
    user = services.auth.user_named(name)
    assert user is not None
    page = anyone.get(PAGE).text
    assert '<a class="docs-home" href="/ui">' in page
    assert "Calls need a token." in page
    assert f'href="/ui/users/{user.id}?tab=access"' in page
    assert '<link rel="stylesheet" href="/ui/docs/static/docs.css">' in page
    assert anyone.get("/ui/docs/static/docs.css").status_code == 200
