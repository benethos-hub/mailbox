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
