"""The pages on a phone, 390 px wide: the navigation behind a button, the
head of a message on three lines, the mail list stacked."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

from playwright.sync_api import Browser, Page, expect

from benethos_mailbox_service.assembly import Services
from benethos_mailbox_service.config import Settings
from benethos_mailbox_service.data.models import ProviderType

from ..conftest import browser_admin, create_account, memory_of
from .conftest import apart, recording, served, sign_in, violations

PHONE = {"width": 390, "height": 844}
WIDE = {"width": 1280, "height": 800}


@contextmanager
def opened(
    browser: Browser, settings: Settings, services: Services, viewport: dict[str, int]
) -> Iterator[tuple[Page, str, str]]:
    """A signed-in page of this width, its base and an account with mail."""
    account = apart(
        create_account, services.accounts, ProviderType.MEMORY, "me@example.com"
    )
    for message in memory_of(services, account.id).messages:
        message.subject = "A subject that goes on for a while " * 3
        message.snippet = "The first words of the text, and more of them " * 4
    context = recording(browser, viewport=viewport)
    page = context.new_page()
    try:
        with served(settings, services) as base:
            sign_in(page, base, *apart(browser_admin, services))
            yield page, base, account.id
    finally:
        context.close()


def _box(page: Page, selector: str) -> dict[str, float]:
    box = page.locator(selector).first.bounding_box()
    assert box is not None, selector
    return box


def test_the_entries_open_from_a_button_on_a_phone(
    browser: Browser, settings: Settings, services: Services
) -> None:
    with opened(browser, settings, services, PHONE) as (page, base, _):
        page.goto(f"{base}/ui")
        entry = page.locator('.nav a[href="/ui/accounts"]')
        expect(entry).to_be_hidden()
        page.click(".nav-button")
        expect(entry).to_be_visible()
        assert _box(page, ".nav")["width"] <= PHONE["width"]
        page.keyboard.press("Escape")
        expect(entry).to_be_hidden()
        assert violations(page) == []


def test_the_entries_stand_open_on_a_wide_screen(
    browser: Browser, settings: Settings, services: Services
) -> None:
    with opened(browser, settings, services, WIDE) as (page, base, _):
        page.goto(f"{base}/ui")
        expect(page.locator('.nav a[href="/ui/accounts"]')).to_be_visible()
        expect(page.locator(".nav-button")).to_be_hidden()


def test_the_head_of_a_message_takes_three_lines_on_a_phone(
    browser: Browser, settings: Settings, services: Services
) -> None:
    with opened(browser, settings, services, PHONE) as (page, base, account):
        page.goto(f"{base}/ui/accounts/{account}/mail/m1")
        heading = _box(page, ".topbar h1")
        trail = _box(page, ".topbar .crumbs")
        actions = _box(page, ".topbar .right")
        assert heading["y"] + heading["height"] <= trail["y"] + 1
        assert trail["height"] < 30
        assert trail["y"] + trail["height"] <= actions["y"] + 1
        assert actions["x"] + actions["width"] <= PHONE["width"]
        assert violations(page) == []


def test_the_mail_list_stacks_on_a_phone(
    browser: Browser, settings: Settings, services: Services
) -> None:
    with opened(browser, settings, services, PHONE) as (page, base, account):
        page.goto(f"{base}/ui/accounts/{account}/mail")
        scroll = page.locator(".table-scroll").first
        assert scroll.evaluate("el => el.scrollWidth <= el.clientWidth")
        heights = page.eval_on_selector_all(
            ".mail-table tbody tr",
            "rows => rows.map(r => r.getBoundingClientRect().height)",
        )
        assert heights and max(heights) < 150, heights
        who = _box(page, ".mail-table tbody tr td.who")
        date = _box(page, ".mail-table tbody tr td.date")
        subject = _box(page, ".mail-table tbody tr td.name")
        assert abs(who["y"] - date["y"]) < 8
        assert subject["y"] >= who["y"] + who["height"] - 1
        assert violations(page) == []


def test_a_template_of_new_role_keeps_its_colon_on_a_phone(
    browser: Browser, settings: Settings, services: Services
) -> None:
    with opened(browser, settings, services, PHONE) as (page, base, _):
        page.goto(f"{base}/ui/roles/new")
        # Where the first letter after each template's button stands.
        places = page.eval_on_selector_all(
            'button[name="fill"]',
            """buttons => buttons.map(button => {
                const range = document.createRange();
                range.setStart(button.nextSibling, 0);
                range.setEnd(button.nextSibling, 1);
                const colon = range.getBoundingClientRect();
                const box = button.getBoundingClientRect();
                return [colon.left - box.right, colon.bottom - box.bottom];
            })""",
        )
        assert len(places) == 4
        for gap, drop in places:
            assert abs(gap) < 1 and abs(drop) < 4
        assert violations(page) == []
