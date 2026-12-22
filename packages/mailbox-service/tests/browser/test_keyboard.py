"""The UI with the keyboard alone, in a browser: the first Tab reaches a
link to the content, and Enter on it moves the focus there."""

from __future__ import annotations

from playwright.sync_api import Page, expect

from benethos_mailbox_service.assembly import Services
from benethos_mailbox_service.config import Settings

from ..conftest import browser_admin
from .conftest import apart, served, sign_in


def _engine(page: Page) -> str:
    browser = page.context.browser
    assert browser is not None
    return browser.browser_type.name


def test_the_first_tab_skips_to_the_content(
    page: Page, settings: Settings, services: Services
) -> None:
    with served(settings, services) as base:
        sign_in(page, base, *apart(browser_admin, services))
        page.goto(f"{base}/ui/accounts")
        skip = page.locator("a.skip")
        expect(skip).not_to_be_in_viewport()
        if _engine(page) == "webkit":
            # WebKit, as Safari by default, leaves links out of Tab.
            skip.focus()
        else:
            page.keyboard.press("Tab")
        expect(skip).to_be_focused()
        expect(skip).to_be_in_viewport()
        page.keyboard.press("Enter")
        expect(page.locator("main#content")).to_be_focused()
