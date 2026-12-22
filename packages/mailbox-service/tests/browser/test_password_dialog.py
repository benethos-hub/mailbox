"""Change password in a browser: the card holds the new password twice,
its button and Enter in a field of the card open the dialog that asks
the proof, as every step does, and a slip in the card shows before it.
A wrong proof leads back to the card, where the new password is typed
anew. With a second factor the dialog asks a code as well, and in
Chromium a passkey, which sends the form with the button pressed."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime

from playwright.sync_api import Page, expect

from benethos_mailbox_service.assembly import Services
from benethos_mailbox_service.config import Settings
from benethos_mailbox_service.data.secrets import totp

from ..conftest import browser_admin
from .conftest import Chromium, add_passkey, apart, served, sign_in, violations

NEW = "a long new passphrase of mine"
DIALOG = "dialog#change-password"
PROOF = "#f-change-password-password"


def _with_codes(services: Services) -> tuple[str, str, list[str]]:
    """The admin with an authenticator app, and its recovery codes,
    which the field of the app's code takes as well."""
    services.vault.initialize()
    name, password = browser_admin(services)
    user = services.auth.user_named(name)
    assert user is not None
    access = services.auth.access_of(user.id)
    assert access is not None
    begun = asyncio.run(services.totp.begin(access, "Phone", password))
    now = totp.code(begun.secret, totp.step_of(datetime.now(UTC)))
    confirmed = services.totp.confirm(access, begun.name, begun.secret, now)
    return name, password, list(confirmed.recovery_codes)


def _signed_in_with(page: Page, base: str, name: str, password: str, code: str) -> None:
    page.goto(f"{base}/ui/login")
    page.fill("#f-name", name)
    page.fill("#f-password", password)
    page.click('form[action="/ui/login"] button[type="submit"]')
    page.wait_for_url(f"{base}/ui/login/code")
    page.fill("#f-login-totp", code)
    page.click('form[action="/ui/login/code"] button[type="submit"]')
    page.wait_for_url(f"{base}/ui")


def _new_password(page: Page, repeat: str = NEW) -> None:
    page.fill("#f-new", NEW)
    page.fill("#f-repeat", repeat)


def test_the_proof_is_asked_in_the_dialog_with_a_code(
    master_key: None, page: Page, settings: Settings, services: Services
) -> None:
    name, password, codes = apart(_with_codes, services)
    with served(settings, services) as base:
        _signed_in_with(page, base, name, password, codes[0])
        page.goto(f"{base}/ui/password")
        dialog = page.locator(DIALOG)
        expect(
            page.locator("form[action='/ui/password'] input[name='current_password']")
        ).to_be_hidden()
        # A slip in the card shows before the proof is asked.
        _new_password(page, NEW + "!")
        page.get_by_role("button", name="Change password").click()
        expect(dialog).to_be_hidden()
        # Enter in a field of the card opens the dialog.
        _new_password(page)
        page.press("#f-repeat", "Enter")
        expect(dialog).to_be_visible()
        expect(page.locator(PROOF)).to_be_focused()
        expect(
            dialog.get_by_text("Your password and a second step confirm it is you.")
        ).to_be_visible()
        # A wrong code: the message at the top, the cursor in the card.
        page.fill(PROOF, password)
        page.fill("#f-change-password-totp", "000000")
        page.press("#f-change-password-totp", "Enter")
        expect(page.locator("main > .notice.err")).to_be_visible()
        expect(dialog).to_be_hidden()
        expect(page.locator("#f-new")).to_be_focused()
        assert violations(page) == []
        # The new password is typed again, then Enter in the dialog sends it.
        _new_password(page)
        page.get_by_role("button", name="Change password").click()
        page.fill(PROOF, password)
        page.fill("#f-change-password-totp", codes[1])
        page.press(PROOF, "Enter")
        expect(page.get_by_text("Password changed.")).to_be_visible()
    assert apart(_signs_in, services, name, NEW)


def _signs_in(services: Services, name: str, password: str) -> bool:
    user = services.auth.user_named(name)
    assert user is not None
    return asyncio.run(services.auth.passwords.matches(user.id, password))


def test_a_passkey_changes_the_password(
    master_key: None, chromium: Chromium, settings: Settings, services: Services
) -> None:
    page = chromium.page
    services.vault.initialize()
    name, password = apart(browser_admin, services)
    with served(settings, services) as served_at:
        base = served_at.replace("127.0.0.1", "localhost")
        sign_in(page, base, name, password)
        add_passkey(page, base, password)
        page.goto(f"{base}/ui/password")
        _new_password(page)
        page.get_by_role("button", name="Change password").click()
        dialog = page.locator(DIALOG)
        expect(dialog).to_be_visible()
        page.fill(PROOF, password)
        dialog.get_by_role("button", name="Change password").click()
        expect(page.get_by_text("Password changed.")).to_be_visible()
        assert violations(page) == []
    assert apart(_signs_in, services, name, NEW)
