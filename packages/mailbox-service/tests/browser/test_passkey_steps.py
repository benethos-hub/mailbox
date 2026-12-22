"""A form whose button carries a value, sent with a passkey as the second
step: the script sends it again with that button once the passkey
answered, so a Save of the page Settings and of a list of addresses
saves, whether Save is clicked, Enter pressed in the password or the
passkey picked under Try another way.

A passkey needs the virtual authenticator of Chromium, so this runs in
Chromium alone, at localhost: browsers make no passkey for an
address."""

from __future__ import annotations

from playwright.sync_api import Page, expect

from benethos_mailbox_service.assembly import Services
from benethos_mailbox_service.config import Settings

from ..conftest import browser_admin
from .conftest import Chromium, add_passkey, apart, served, sign_in, violations

LOCAL = "http://127.0.0.1:8080/v1/links/"


def _settings_saved(page: Page, base: str, password: str, hours: str, how: str) -> None:
    """One setting changed and saved with the passkey, its dialog sent
    as ``how`` says."""
    page.goto(f"{base}/ui/settings?open=all")
    page.fill('input[name="s.session_idle_hours"]', hours)
    page.locator('button[form="settings-form"]').click()
    dialog = page.locator("dialog#save-settings")
    expect(dialog).to_be_visible()
    page.fill("#f-save-settings-password", password)
    if how == "click":
        dialog.get_by_role("button", name="Save").click()
    elif how == "enter":
        page.press("#f-save-settings-password", "Enter")
    else:
        dialog.locator("button[data-ways-other]").click()
        dialog.locator('button[data-way-pick="passkey"]').click()
    expect(page.get_by_text("1 setting changed.")).to_be_visible()


def test_a_save_with_a_passkey_sends_the_button_it_was_sent_with(
    master_key: None, chromium: Chromium, settings: Settings, services: Services
) -> None:
    page = chromium.page
    services.vault.initialize()
    name, password = apart(browser_admin, services)
    user = services.auth.user_named(name)
    assert user is not None
    with served(settings, services) as served_at:
        base = served_at.replace("127.0.0.1", "localhost")
        sign_in(page, base, name, password)
        add_passkey(page, base, password)
        live = services.settings.live
        for hours, how in (("0.5", "click"), ("2", "enter"), ("3", "picked")):
            _settings_saved(page, base, password, hours, how)
            assert live.current().session_idle_hours == float(hours)

        page.goto(f"{base}/ui/users/{user.id}?tab=settings")
        page.fill("#f-urls-new", LOCAL)
        page.press("#f-urls-new", "Enter")
        page.locator('button[name="step"][value="review"]').click()
        dialog = page.locator("dialog#save-urls")
        expect(dialog).to_be_visible()
        page.fill("#f-save-urls-password", password)
        dialog.get_by_role("button", name="Save").click()
        expect(page.get_by_text("Saved. 1 kept.")).to_be_visible()
        assert violations(page) == []
    assert services.repositories.users.get(user.id).attach_urls == [LOCAL]
