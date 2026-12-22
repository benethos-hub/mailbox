"""The times of the UI in the zone of the browser, which the page's own
script names in a cookie, and in the zone a person chooses on the tab
Settings of their own page, in a field searched by any part of a name."""

from __future__ import annotations

import re

from playwright.sync_api import Browser, Page, expect

from benethos_mailbox_service.assembly import Services
from benethos_mailbox_service.config import Settings

from ..conftest import browser_admin
from .conftest import apart, recording, served, sign_in, violations


def _shown(page: Page) -> str:
    """What a person reads on the page. Its source holds random values as
    well, such as the token of its forms, and one in some thousands of
    those holds any three letters."""
    return page.locator("body").inner_text()


def test_times_follow_the_browser_and_then_the_choice(
    browser: Browser, settings: Settings, services: Services
) -> None:
    context = recording(browser, timezone_id="Asia/Tokyo")
    page = context.new_page()
    try:
        with served(settings, services) as base:
            sign_in(page, base, *apart(browser_admin, services))
            own = page.locator('a.item:has-text("Your page")').get_attribute("href")
            page.goto(f"{base}{own}?tab=access")
            expect(page.locator("footer")).to_contain_text("Times in Asia/Tokyo")
            assert re.search(r"\d{4}-\d\d-\d\d \d\d:\d\d JST", _shown(page))

            page.goto(f"{base}{own}?tab=settings")
            zone = page.locator("#f-zone")
            expect(zone).to_have_attribute(
                "placeholder", "As this browser (Asia/Tokyo)"
            )
            # The browser offers every name holding what was typed.
            expect(
                page.locator('#zone-names option[value="America/St_Johns"]')
            ).to_have_count(1)
            zone.fill("America/St_Johns")
            # The suggestions of the field may cover its Save, the last row
            # of the card right under it: closed as after a choice.
            zone.press("Escape")
            page.click('form[action="/ui/time-zone"] button[type="submit"]')
            expect(
                page.get_by_text("Times are now in America/St_Johns.")
            ).to_be_visible()
            assert violations(page) == []

            page.goto(f"{base}{own}?tab=access")
            expect(page.locator("footer")).to_contain_text("Times in America/St_Johns")
            assert re.search(r"\d{4}-\d\d-\d\d \d\d:\d\d N[SD]T", _shown(page))
            assert "JST" not in _shown(page)
    finally:
        context.close()
