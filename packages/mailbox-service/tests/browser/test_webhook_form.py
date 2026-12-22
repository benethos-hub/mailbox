"""The choice of accounts of a webhook: Every account takes the ticks
away, a tick chooses Only these. Without the script the service refuses
a form that names both (test_ui_webhooks.py)."""

from __future__ import annotations

from playwright.sync_api import Page

from benethos_mailbox_service.assembly import Services
from benethos_mailbox_service.config import Settings
from benethos_mailbox_service.data.models import ProviderType

from ..conftest import browser_admin, create_account
from .conftest import apart, served, sign_in


def test_every_account_and_a_tick_exclude_each_other(
    page: Page, settings: Settings, services: Services
) -> None:
    for email in ("one@example.com", "two@example.com"):
        apart(create_account, services.accounts, ProviderType.MEMORY, email)
    with served(settings, services) as base:
        sign_in(page, base, *apart(browser_admin, services))
        page.goto(f"{base}/ui/webhooks/new")
        every = page.locator('input[name="every"][value="1"]')
        these = page.locator('input[name="every"][value="0"]')
        ticks = page.locator('input[name="accounts"]')
        assert every.is_checked() and ticks.count() == 2
        ticks.nth(0).check()
        ticks.nth(1).check()
        assert these.is_checked() and not every.is_checked()
        every.check()
        assert [ticks.nth(i).is_checked() for i in range(2)] == [False, False]
        ticks.nth(1).check()
        assert these.is_checked()
