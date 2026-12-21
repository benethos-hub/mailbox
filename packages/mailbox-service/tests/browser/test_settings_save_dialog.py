"""The dialog of a Save on the page Settings in a browser: Enter in its
password saves, and each change reads as its label, a colon and what
changes."""

from __future__ import annotations

from playwright.sync_api import Page, expect

from benethos_mailbox_service.assembly import Services, build_services
from benethos_mailbox_service.config import Settings
from benethos_mailbox_service.domain.activity import HOST

from ..conftest import CHEAP, browser_admin
from .conftest import apart, served, sign_in


def test_enter_in_the_password_of_the_dialog_saves(
    page: Page, settings: Settings, services: Services
) -> None:
    name, password = apart(browser_admin, services)
    with served(settings, services) as base:
        sign_in(page, base, name, password)
        page.goto(f"{base}/ui/settings?open=all")
        page.fill('input[name="s.session_idle_hours"]', "0.5")
        page.locator('button[form="settings-form"]').click()
        dialog = page.locator("dialog#save-settings")
        expect(dialog).to_be_visible()
        page.fill("#f-save-settings-password", password)
        page.locator("#f-save-settings-password").press("Enter")
        expect(page.get_by_text("1 setting changed.")).to_be_visible()
    assert services.settings.live.current().session_idle_hours == 0.5


def test_enter_in_the_other_dialogs_that_ask_the_password(
    page: Page, master_key: None
) -> None:
    """The app of a provider, Take from the configuration and the import
    each have a form of their own: Enter in the password sends it."""
    settings = Settings(storage="memory", audit_days=30)
    services = build_services(settings, password_hasher=CHEAP)
    services.vault.initialize()
    name, password = apart(browser_admin, services)
    live = services.settings.live
    apart(live.use_file, HOST)
    with served(settings, services) as base:
        sign_in(page, base, name, password)
        page.goto(f"{base}/ui/settings")
        page.click('button[data-dialog="import"]')
        page.fill("#f-import-password", password)
        page.locator("#f-import-password").press("Enter")
        expect(page.locator(".notice.ok")).to_be_visible()
        apart(live.save, {"audit_days": 60}, (), HOST)
        page.goto(f"{base}/ui/settings?open=all")
        page.click('button[data-dialog="take-audit_days"]')
        page.fill("#f-take-audit_days-password", password)
        page.locator("#f-take-audit_days-password").press("Enter")
        expect(page.locator(".notice.ok")).to_be_visible()
        assert live.current().audit_days == 30
        page.goto(f"{base}/ui/settings?open=accounts")
        page.click('button[data-dialog="app-google"]')
        page.fill("#f-app-google-client", "client.example.org")
        page.fill("#f-app-google-secret", "a-secret-of-the-client")
        page.fill("#f-app-google-password", password)
        page.locator("#f-app-google-password").press("Enter")
        expect(page.get_by_text("App changed.")).to_be_visible()


# Where the colon after a change's label stands against the label: the
# gap between them and whether it is on the label's line.
COLON = """li => {
    const label = li.querySelector("strong");
    const text = label.nextSibling;
    const range = document.createRange();
    range.setStart(text, 0);
    range.setEnd(text, 1);
    const colon = range.getBoundingClientRect();
    const box = label.getBoundingClientRect();
    return [text.textContent[0], colon.left - box.right, colon.top - box.top];
}"""


def test_the_colon_of_a_change_stands_at_its_label(
    page: Page, settings: Settings, services: Services
) -> None:
    name, password = apart(browser_admin, services)
    long = [f"app-{at}.example.org" for at in range(12)]
    with served(settings, services) as base:
        sign_in(page, base, name, password)
        page.goto(f"{base}/ui/settings?open=all")
        page.fill('input[name="s.session_idle_hours"]', "81")
        for host in long:
            page.fill("#f-s-connect_redirect_hosts-new", host)
            page.keyboard.press("Enter")
        page.locator('button[form="settings-form"]').click()
        rows = page.locator("dialog#save-settings ul.changes > li")
        expect(rows).to_have_count(2)
        for at in range(2):
            mark, gap, drop = rows.nth(at).evaluate(COLON)
            assert mark == ":" and abs(gap) < 1 and abs(drop) < 4, (mark, gap, drop)
