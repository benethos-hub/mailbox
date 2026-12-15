"""The parts of a page that reload their state by themselves: the table of
the accounts list after 30 seconds."""

from __future__ import annotations

from playwright.sync_api import Browser, Page, Request

from benethos_mailbox_service.assembly import Services
from benethos_mailbox_service.config import Settings
from benethos_mailbox_service.data.models import ProviderType
from benethos_mailbox_service.web.pages.session import RELOAD_HEADER

from ..conftest import browser_admin, create_account
from .conftest import apart, recording, served, sign_in, violations

# The interval of the parts, with a second to spare.
INTERVAL = "00:31"


def _reloads(page: Page) -> list[str]:
    """The URLs of the reloads the page asks for from now on."""
    asked: list[str] = []

    def heard(request: Request) -> None:
        if request.headers.get(RELOAD_HEADER.lower()) == "1":
            asked.append(request.url)

    page.on("request", heard)
    return asked


def test_the_accounts_table_shows_a_new_account_after_the_interval(
    browser: Browser, settings: Settings, services: Services
) -> None:
    apart(create_account, services.accounts, ProviderType.MEMORY, "anna@example.com")
    context = recording(browser)
    page = context.new_page()
    try:
        with served(settings, services) as base:
            sign_in(page, base, *apart(browser_admin, services))
            page.clock.install()
            page.goto(f"{base}/ui/accounts?provider=memory")
            page.fill('input[name="address"]', "typed")
            asked = _reloads(page)
            apart(
                create_account,
                services.accounts,
                ProviderType.MEMORY,
                "ben@example.com",
            )
            assert page.locator("text=ben@example.com").count() == 0
            page.clock.run_for(INTERVAL)
            page.wait_for_selector("#accounts-table >> text=ben@example.com")
            assert asked == [f"{base}/ui/accounts?provider=memory"]
            assert page.input_value('input[name="address"]') == "typed"
            assert violations(page) == []
    finally:
        context.close()
