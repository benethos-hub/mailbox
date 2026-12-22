"""Back from the page that followed: a browser may put back what was typed
and ticked after the scripts ran, without a word to them. Whatever the
browser puts back, what the script makes of the fields fits them."""

from __future__ import annotations

from playwright.sync_api import Page, expect

from benethos_mailbox_service.assembly import Services
from benethos_mailbox_service.config import Settings

from ..conftest import browser_admin, browser_user
from .conftest import apart, served, sign_in


def _away_and_back(page: Page, base: str) -> None:
    page.click('a[href="/ui/log"]')
    page.wait_for_url(f"{base}/ui/log")
    page.go_back()
    page.wait_for_load_state()


def test_what_the_script_shows_fits_the_fields_that_came_back(
    page: Page, settings: Settings, services: Services
) -> None:
    page.on("dialog", lambda dialog: dialog.accept())
    for name in ("first", "second"):
        apart(lambda name=name: browser_user(services, name=name))
    with served(settings, services) as base:
        sign_in(page, base, *apart(browser_admin, services))

        # Settings: the change is counted, marked and can be saved.
        page.goto(f"{base}/ui/settings?open=all")
        hours = page.locator('input[name="s.session_idle_hours"]')
        hours.fill("9")
        _away_and_back(page, base)
        changed = hours.input_value() == "9"
        save = page.locator('button[form="settings-form"]')
        mark = page.locator('[data-setting="session_idle_hours"] [data-changed-mark]')
        expect(save).to_be_visible(visible=changed)
        expect(mark).to_be_visible(visible=changed)
        expect(page.locator("[data-save-count]")).to_have_text(
            "1 change" if changed else ""
        )

        # Users: the bar counts the boxes ticked.
        page.goto(f"{base}/ui/users")
        for name in ("first", "second"):
            page.check(f'input[name="user"][aria-label="Tick {name}"]')
        _away_and_back(page, base)
        ticked = page.locator('input[name="user"]:checked').count()
        expect(page.locator("#users-batch [data-batch-count]")).to_have_text(
            f"{ticked} ticked" if ticked else "None ticked"
        )

        # New user: the box of the one-time password goes with the choice.
        page.goto(f"{base}/ui/users/new")
        with_ui = page.locator('input[name="signs_in_to"][value="ui"]')
        with_ui.check()
        _away_and_back(page, base)
        box = page.locator('input[name="one_time"]')
        if with_ui.is_checked():
            expect(box).to_be_visible()
            expect(box).to_be_enabled()
        else:
            expect(box).to_be_hidden()


def test_chromium_brings_the_fields_back(
    page: Page, settings: Settings, services: Services
) -> None:
    """The test above says something only where a browser does so."""
    page.on("dialog", lambda dialog: dialog.accept())
    with served(settings, services) as base:
        sign_in(page, base, *apart(browser_admin, services))
        page.goto(f"{base}/ui/settings?open=all")
        hours = page.locator('input[name="s.session_idle_hours"]')
        hours.fill("9")
        _away_and_back(page, base)
        browser = page.context.browser
        assert browser is not None
        if browser.browser_type.name == "chromium":
            expect(hours).to_have_value("9")
