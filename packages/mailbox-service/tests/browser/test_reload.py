"""The parts of a page that reload their state by themselves: the table of
the accounts list after 30 seconds, and no poll while the tab is
hidden. A part keeps the place of the person: it does not dim while it
asks, does not reload while the focus is inside, and a table scrolled
sideways stands where it stood."""

from __future__ import annotations

from playwright.sync_api import Browser, Page, Request, Route, expect

from benethos_mailbox_service.assembly import Services
from benethos_mailbox_service.config import Settings
from benethos_mailbox_service.data.models import ProviderType
from benethos_mailbox_service.web.pages.session import RELOAD_HEADER

from ..conftest import browser_admin, create_account
from .conftest import apart, recording, served, sign_in, violations
from .phone_helpers import PHONE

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


def test_a_part_that_reloads_keeps_the_place_of_the_person(
    browser: Browser, settings: Settings, services: Services
) -> None:
    apart(create_account, services.accounts, ProviderType.MEMORY, "anna@example.com")
    context = recording(browser, viewport=PHONE)
    page = context.new_page()
    try:
        with served(settings, services) as base:
            sign_in(page, base, *apart(browser_admin, services))
            page.clock.install()
            page.goto(f"{base}/ui/accounts")
            # The focus inside: no reload.
            asked = _reloads(page)
            page.focus("#accounts-table a")
            page.clock.run_for(INTERVAL)
            page.wait_for_timeout(300)
            assert asked == []
            page.focus('input[name="address"]')

            # Scrolled sideways, held while the answer is on its way: the
            # part does not dim, and stands where it stood once swapped.
            block = "#accounts-table .table-scroll"
            page.eval_on_selector(block, "el => { el.scrollLeft = 80; }")
            place = page.eval_on_selector(block, "el => el.scrollLeft")
            assert place > 0
            held: list[Route] = []
            page.route(f"{base}/ui/accounts", held.append)
            apart(
                create_account,
                services.accounts,
                ProviderType.MEMORY,
                "ben@example.com",
            )
            page.clock.run_for(INTERVAL)
            for _ in range(50):
                if held:
                    break
                page.wait_for_timeout(50)
            assert held
            page.wait_for_timeout(300)
            assert (
                page.eval_on_selector(
                    "#accounts-table", "el => getComputedStyle(el).opacity"
                )
                == "1"
            )
            held[0].continue_()
            page.wait_for_selector("#accounts-table >> text=ben@example.com")
            # Settled after the swap: asked until it stands, a while at most.
            for _ in range(20):
                if page.eval_on_selector(block, "el => el.scrollLeft") == place:
                    break
                page.wait_for_timeout(50)
            assert page.eval_on_selector(block, "el => el.scrollLeft") == place
    finally:
        context.close()


def test_a_reload_that_fails_leaves_the_table_and_asks_again(
    browser: Browser, settings: Settings, services: Services
) -> None:
    """An error is answered with a whole page, which does not belong in
    place of a table."""
    apart(create_account, services.accounts, ProviderType.MEMORY, "anna@example.com")
    context = recording(browser)
    page = context.new_page()
    try:
        with served(settings, services) as base:
            sign_in(page, base, *apart(browser_admin, services))
            page.clock.install()
            page.goto(f"{base}/ui/accounts")
            away = (
                "<!DOCTYPE html><html><body><h1>Service Unavailable</h1></body></html>"
            )
            failed: list[int] = []

            def fails(route: Route) -> None:
                failed.append(1)
                status = [503, 500, 429][len(failed) - 1]
                route.fulfill(status=status, body=away, content_type="text/html")

            for _ in range(3):
                page.route(f"{base}/ui/accounts", fails, times=1)
                with page.expect_response(f"{base}/ui/accounts"):
                    page.clock.run_for(INTERVAL)
                expect(page.locator("#accounts-table")).to_contain_text("anna@")
                expect(page.locator("h1")).to_have_count(1)
            assert len(failed) == 3
            apart(
                create_account,
                services.accounts,
                ProviderType.MEMORY,
                "ben@example.com",
            )
            page.clock.run_for(INTERVAL)
            expect(page.locator("#accounts-table")).to_contain_text("ben@")
    finally:
        context.close()
