"""Tables on a phone, 390 px wide: the actions of a row stay in view at
the right edge, a shadow says that the table goes on, and the scrolling
block is reached by the keyboard under a name."""

from __future__ import annotations

from playwright.sync_api import Browser, expect

from benethos_mailbox_service.assembly import Services
from benethos_mailbox_service.config import Settings

from .phone_helpers import PHONE, WIDE, box_of, opened


def test_the_actions_of_a_row_stay_in_view_on_a_phone(
    browser: Browser, settings: Settings, services: Services
) -> None:
    with opened(browser, settings, services, PHONE) as (page, base, _):
        page.goto(f"{base}/ui/accounts")
        block = page.locator(".table-scroll").first
        expect(block).to_have_attribute("tabindex", "0")
        expect(block).to_have_attribute("aria-label", "1 account, scrolls sideways")
        expect(block).to_have_class("table-scroll more")
        mail = box_of(page, "td.actions a")
        assert mail["x"] + mail["width"] <= PHONE["width"]
        expect(page.locator("th", has_text="Credentials")).to_be_hidden()
        block.evaluate("el => { el.scrollLeft = el.scrollWidth; }")
        expect(block).to_have_class("table-scroll")


def test_a_table_that_fits_is_no_stop_of_the_keyboard(
    browser: Browser, settings: Settings, services: Services
) -> None:
    with opened(browser, settings, services, WIDE) as (page, base, _):
        page.goto(f"{base}/ui/accounts")
        block = page.locator(".table-scroll").first
        expect(block).not_to_have_attribute("tabindex", "0")
        expect(page.locator("th", has_text="Credentials")).to_be_visible()
