"""The parts of a page that reload their state by themselves: the table of
the accounts list after 30 seconds, and no poll while the tab is
hidden."""

from __future__ import annotations

from playwright.sync_api import Browser, Page, Request, expect

from benethos_mailbox_service.assembly import Services
from benethos_mailbox_service.config import Settings
from benethos_mailbox_service.data.models import ProviderType
from benethos_mailbox_service.web.pages.session import RELOAD_HEADER

from ..conftest import browser_admin, create_account
from .conftest import apart, recording, served, sign_in, violations

# The interval of the parts, with a second to spare.
INTERVAL = "00:31"
# How a test sets whether the tab is hidden, as a browser does.
_SHOWN = """shown => {
  Object.defineProperty(document, 'hidden', {value: !shown, configurable: true});
  Object.defineProperty(document, 'visibilityState',
    {value: shown ? 'visible' : 'hidden', configurable: true});
  document.dispatchEvent(new Event('visibilitychange'));
}"""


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
            # Typed into the search, it narrows the table, and again once
            # the table reloaded.
            page.fill('input[name="address"]', "ben")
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
            assert page.input_value('input[name="address"]') == "ben"
            expect(page.locator("#accounts-table tr", has_text="anna@")).to_be_hidden()
            assert violations(page) == []
    finally:
        context.close()


def test_a_hidden_tab_does_not_reload_and_asks_once_it_shows(
    browser: Browser, settings: Settings, services: Services
) -> None:
    context = recording(browser)
    page = context.new_page()
    try:
        with served(settings, services) as base:
            sign_in(page, base, *apart(browser_admin, services))
            page.clock.install()
            page.goto(f"{base}/ui")
            asked = _reloads(page)
            page.evaluate(_SHOWN, False)
            page.clock.run_for(INTERVAL)
            page.clock.run_for(INTERVAL)
            page.wait_for_timeout(300)
            assert asked == []
            with page.expect_request(lambda r: RELOAD_HEADER.lower() in r.headers):
                page.evaluate(_SHOWN, True)
            page.wait_for_load_state("networkidle")
            assert asked == [f"{base}/ui"]
            assert page.locator("#service-card").count() == 1
            assert violations(page) == []
    finally:
        context.close()
