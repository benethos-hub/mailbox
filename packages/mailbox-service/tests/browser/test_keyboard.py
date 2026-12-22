"""The UI with the keyboard alone, in a browser: the first Tab reaches a
link to the content, and Enter on it moves the focus there."""

from __future__ import annotations

import re

from playwright.sync_api import Page, expect

from benethos_mailbox_service.assembly import Services
from benethos_mailbox_service.config import Settings
from benethos_mailbox_service.data.models import ProviderType

from ..conftest import browser_admin, create_account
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


# The ring of the element with the focus: width, style and offset.
RING = """el => {
    const style = getComputedStyle(el);
    return [style.outlineWidth, style.outlineStyle, style.outlineOffset];
}"""


def test_the_focus_ring_shows_on_a_folding_card_a_tab_and_a_primary_button(
    page: Page, settings: Settings, services: Services
) -> None:
    name, password = apart(browser_admin, services)
    with served(settings, services) as base:
        sign_in(page, base, name, password)
        page.goto(f"{base}/ui/settings")
        # A key pressed first: a focus after it counts as the keyboard's.
        page.keyboard.press("Shift")
        summary = page.locator("details.card > summary.card-summary").first
        summary.focus()
        assert summary.evaluate(RING) == ["2px", "solid", "-2px"]
        user = services.auth.user_named(name)
        assert user is not None
        page.goto(f"{base}/ui/users/{user.id}")
        page.keyboard.press("Shift")
        tab = page.locator(".tabs a").nth(1)
        tab.focus()
        assert tab.evaluate(RING) == ["2px", "solid", "-2px"]
        # A button takes the ring when Tab reaches it, not from a script.
        page.goto(f"{base}/ui/users/new")
        primary = page.locator("main form button.primary").last
        page.locator("#f-name").focus()
        for _ in range(30):
            if primary.evaluate("el => el === document.activeElement"):
                break
            page.keyboard.press("Tab")
        assert primary.evaluate(RING) == ["2px", "solid", "2px"]


def test_a_form_at_a_row_gives_the_focus_back_and_a_menu_closes_behind_it(
    page: Page, settings: Settings, services: Services
) -> None:
    account = apart(
        create_account, services.accounts, ProviderType.MEMORY, "me@example.com"
    )
    with served(settings, services) as base:
        sign_in(page, base, *apart(browser_admin, services))
        page.goto(f"{base}/ui/accounts/{account.id}/mail")
        opener = page.get_by_role("button", name="New folder")
        opener.click()
        expect(page.locator("#f-new-folder")).to_be_focused()
        page.keyboard.press("Escape")
        expect(page.locator("#new-folder")).not_to_have_class(re.compile("open"))
        expect(opener).to_be_focused()
        opener.click()
        page.locator("#new-folder [data-close]").click()
        expect(opener).to_be_focused()
        # The account menu, left by the keyboard, closes.
        menu = page.locator("details.account-menu")
        menu.locator("summary").click()
        expect(menu).to_have_attribute("open", "")
        page.locator("main#content").focus()
        expect(menu).not_to_have_attribute("open", "")


def test_a_dialog_closed_gives_the_focus_back_to_its_button(
    master_key: None, page: Page, settings: Settings, services: Services
) -> None:
    """The browser does it, with Escape and with Cancel, for a dialog
    opened from the keyboard."""
    services.vault.initialize()
    with served(settings, services) as base:
        sign_in(page, base, *apart(browser_admin, services))
        page.goto(f"{base}/ui/settings?open=accounts")
        opener = page.locator('button[data-dialog="app-google"]')
        dialog = page.locator("dialog#app-google")
        for closes in ("Escape", "Enter"):
            opener.focus()
            page.keyboard.press("Enter")
            expect(dialog).to_be_visible()
            if closes == "Enter":
                dialog.get_by_role("button", name="Cancel").focus()
            page.keyboard.press(closes)
            expect(dialog).to_be_hidden()
            expect(opener).to_be_focused()
