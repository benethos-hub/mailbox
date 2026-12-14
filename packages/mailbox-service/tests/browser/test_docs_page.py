"""The API documentation /ui/docs in real browsers, after the sign-in:
Swagger UI from the service's own copy shows the operations of the
document, under its content security policy, and no request leaves the
service."""

from __future__ import annotations

from playwright.sync_api import Page

from benethos_mailbox_service.assembly import Services
from benethos_mailbox_service.config import Settings

from ..conftest import browser_admin
from .conftest import apart, served, sign_in, violations

# Swagger UI draws one block per operation.
OPERATION = ".opblock"


def test_the_documentation_page_shows_the_api_from_the_service_alone(
    page: Page, settings: Settings, services: Services
) -> None:
    asked: list[str] = []
    failed: list[str] = []
    page.on("request", lambda request: asked.append(request.url))
    page.on(
        "response",
        lambda answer: (
            failed.append(f"{answer.status} {answer.url}")
            if answer.status >= 400
            else None
        ),
    )
    page.on(
        "requestfailed",
        lambda request: failed.append(f"{request.failure} {request.url}"),
    )
    with served(settings, services) as base:
        sign_in(page, base, *apart(browser_admin, services))
        page.goto(f"{base}/ui/docs")
        page.wait_for_selector(OPERATION)
        shown = page.locator(OPERATION).count()
        broken = violations(page)
    elsewhere = [url for url in asked if not url.startswith((f"{base}/", "data:"))]
    assert shown > 50, shown
    assert elsewhere == []
    assert failed == []
    assert broken == []
