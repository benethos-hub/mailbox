"""The question of Send in a browser names who gets the message: the
recipients a reply was filled with, and what was typed since."""

from __future__ import annotations

from playwright.sync_api import Page, expect

from benethos_mailbox_service.assembly import Services
from benethos_mailbox_service.config import Settings
from benethos_mailbox_service.data.models import ProviderType

from ..conftest import browser_admin, create_account
from .conftest import apart, served, sign_in


def test_the_question_of_send_names_the_recipients(
    page: Page, settings: Settings, services: Services
) -> None:
    account = apart(
        create_account, services.accounts, ProviderType.MEMORY, "me@example.com"
    )
    with served(settings, services) as base:
        sign_in(page, base, *apart(browser_admin, services))
        page.goto(f"{base}/ui/accounts/{account.id}/compose?original=m1&action=reply")
        page.fill("#f-cc", "cy@example.org")
        page.get_by_role("button", name="Send", exact=True).click()
        text = page.locator("#confirm-text")
        expect(text).to_contain_text("It goes to")
        expect(text).to_contain_text("alice@example.com")
        expect(text).to_contain_text("cy@example.org")
        page.click("dialog#confirm button[value=cancel]")
