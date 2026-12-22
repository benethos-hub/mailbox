"""The API documentation /ui/docs in real browsers, after the sign-in:
Swagger UI from the service's own copy shows the operations of the
document, under its content security policy, and no request leaves the
service."""

from __future__ import annotations

from playwright.sync_api import Page, Response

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
    found: set[str] = set()
    aborted: list[tuple[str, str]] = []

    def answered(answer: Response) -> None:
        if answer.status >= 400:
            failed.append(f"{answer.status} {answer.url}")
        else:
            found.add(answer.url)

    page.on("request", lambda request: asked.append(request.url))
    page.on("response", answered)
    # A browser drops a load when the page moves on, as Firefox does with
    # the icon of the sign-in page: that counts only for a file that was
    # never answered.
    page.on(
        "requestfailed",
        lambda request: aborted.append((str(request.failure), request.url)),
    )
    with served(settings, services) as base:
        sign_in(page, base, *apart(browser_admin, services))
        page.goto(f"{base}/ui/docs")
        page.wait_for_selector(OPERATION)
        shown = page.locator(OPERATION).count()
        broken = violations(page)
        # A bar of our own above Swagger UI leads back to the UI.
        bar_seen = page.get_by_text("Calls need a token.").is_visible()
        page.locator("a.docs-home").click()
        page.wait_for_url(f"{base}/ui")
        back_home = True
    failed.extend(f"{why} {url}" for why, url in aborted if url not in found)
    elsewhere = [url for url in asked if not url.startswith((f"{base}/", "data:"))]
    assert shown > 50, shown
    assert bar_seen and back_home, (bar_seen, back_home)
    assert elsewhere == []
    assert failed == []
    assert broken == []
