"""Passkeys in a real browser: the script hands the options to WebAuthn,
a virtual authenticator of Chromium makes and signs the passkey, and the
answer signs in after the password (docs/mailbox-service/AUTHENTICATION.md 4, 5).

Only Chromium offers a virtual authenticator, through its DevTools
protocol, so this test runs in Chromium alone. The service is reached
at localhost: browsers make no passkey for an address."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass

import pytest
from playwright.sync_api import CDPSession, Page, Playwright, expect

from benethos_mailbox_service.assembly import Services
from benethos_mailbox_service.config import Settings
from benethos_mailbox_service.data.models import ActivityFilter, Grant
from benethos_mailbox_service.domain.activity import HOST

from ..conftest import ADMIN, browser_user
from .conftest import _RECORD, apart, served, violations

READER = Grant(accounts=["*"], allow=["mail.read"])


@dataclass(frozen=True)
class Chromium:
    """A page of Chromium and its virtual authenticator."""

    page: Page
    devtools: CDPSession
    authenticator: str

    def verifies(self, on: bool) -> None:
        """Whether the authenticator confirms its user: off, the browser
        answers as when the person cancels."""
        self.devtools.send(
            "WebAuthn.setUserVerified",
            {"authenticatorId": self.authenticator, "isUserVerified": on},
        )


@pytest.fixture
def chromium(playwright: Playwright) -> Iterator[Chromium]:
    """A page of Chromium with a virtual authenticator that holds
    passkeys, verifies its user and needs no touch."""
    browser = playwright.chromium.launch()
    context = browser.new_context()
    context.add_init_script(_RECORD)
    page = context.new_page()
    devtools = context.new_cdp_session(page)
    devtools.send("WebAuthn.enable")
    added = devtools.send(
        "WebAuthn.addVirtualAuthenticator",
        {
            "options": {
                "protocol": "ctap2",
                "transport": "internal",
                "hasResidentKey": True,
                "hasUserVerification": True,
                "isUserVerified": True,
                "automaticPresenceSimulation": True,
            }
        },
    )
    yield Chromium(page, devtools, added["authenticatorId"])
    browser.close()


def _password(page: Page, base: str, name: str, password: str) -> None:
    """The sign-in form sent with the name and the password."""
    page.goto(f"{base}/ui/login")
    page.fill("#f-name", name)
    page.fill("#f-password", password)
    page.click('form[action="/ui/login"] button[type="submit"]')


def _not_confirmed(chromium: Chromium) -> None:
    """On the code page: a passkey not confirmed says so, and the form
    is free again."""
    page = chromium.page
    chromium.verifies(False)
    page.click('form[action="/ui/login/code"] button[type="submit"]')
    expect(page.locator("[data-passkey-status]")).to_contain_text("not used")
    expect(page.locator('form[action="/ui/login/code"] button.primary')).to_be_enabled()
    chromium.verifies(True)


def test_a_passkey_is_made_and_signs_in(
    master_key: None, chromium: Chromium, settings: Settings, services: Services
) -> None:
    page = chromium.page
    services.vault.initialize()
    name, password = apart(browser_user, services, READER)
    # Two sign-ins in a few seconds pass the brake on unknown callers.
    services.settings.live.take_once()
    services.settings.live.set("rate_limit_anonymous_per_minute", 0, HOST)
    with served(settings, services) as served_at:
        base = served_at.replace("127.0.0.1", "localhost")
        _password(page, base, name, password)
        page.wait_for_url(f"{base}/ui")

        page.goto(f"{base}/ui/second-factor")
        page.click('button[data-dialog="add-passkey"]')
        page.fill("#f-passkey-name", "Laptop")
        page.fill("#f-passkey-password", password)
        page.click('form[action="/ui/second-factor/passkeys/begin"] button.primary')
        make = page.locator("button[data-passkey-create]")
        expect(make).to_be_visible()
        make.click()
        expect(page.get_by_text("Second factor on.")).to_be_visible()
        expect(page.locator("#recovery-codes li")).to_have_count(10)
        expect(page.locator('td.name:text-is("Laptop")')).to_be_visible()
        assert violations(page) == []

        page.context.clear_cookies()
        _password(page, base, name, password)
        page.wait_for_url(f"{base}/ui/login/code")
        _not_confirmed(chromium)
        # The passkey shows first. Another way lists the recovery code
        # beside it, and the passkey picked there signs in at once.
        expect(page.locator('[data-way="passkey"]')).to_be_visible()
        expect(page.locator('[data-way="recovery"]')).to_be_hidden()
        page.click("button[data-ways-other]")
        expect(page.locator("button[data-way-pick]:visible")).to_have_count(2)
        # While the list shows, the form's button waits for a pick.
        send = page.locator('form[action="/ui/login/code"] button[type="submit"]')
        expect(send).to_be_disabled()
        expect(page.locator('button[data-way-pick="passkey"]')).to_be_focused()
        page.click('button[data-way-pick="passkey"]')
        page.wait_for_url(f"{base}/ui")
        assert violations(page) == []

        # In a dialog of the page, the passkey confirms when it is sent.
        page.goto(f"{base}/ui/second-factor")
        page.click('button[data-dialog="new-codes"]')
        page.fill("#f-codes-password", password)
        page.click('form[action="/ui/second-factor/codes"] button.primary')
        expect(page.get_by_text("New recovery codes.")).to_be_visible()
        assert violations(page) == []

        # The code page sent with its button asks for the passkey too.
        page.context.clear_cookies()
        _password(page, base, name, password)
        page.wait_for_url(f"{base}/ui/login/code")
        page.click('form[action="/ui/login/code"] button[type="submit"]')
        page.wait_for_url(f"{base}/ui")
    found = services.audit.list_activity(
        ADMIN, limit=10, matching=ActivityFilter(activity="auth.signed_in")
    )
    assert [record.credential for record in found.items][0] == "password+passkey"
