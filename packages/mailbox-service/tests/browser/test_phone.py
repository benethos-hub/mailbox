"""The pages on a phone, 390 px wide: the navigation behind a button, the
head of a message on three lines, the mail list stacked."""

from __future__ import annotations

from playwright.sync_api import Browser, Page, expect

from benethos_mailbox_service.assembly import Services
from benethos_mailbox_service.config import Settings

from .conftest import violations
from .phone_helpers import PHONE, TABLET, WIDE, box_of, opened


def test_the_entries_open_from_a_button_on_a_phone(
    browser: Browser, settings: Settings, services: Services
) -> None:
    with opened(browser, settings, services, PHONE) as (page, base, _):
        page.goto(f"{base}/ui")
        entry = page.locator('.nav a[href="/ui/accounts"]')
        expect(entry).to_be_hidden()
        page.click(".nav-button")
        expect(entry).to_be_visible()
        assert box_of(page, ".nav")["width"] <= PHONE["width"]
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
        heading = box_of(page, ".topbar h1")
        trail = box_of(page, ".topbar .crumbs")
        actions = box_of(page, ".topbar .right")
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
        who = box_of(page, ".mail-table tbody tr td.who")
        date = box_of(page, ".mail-table tbody tr td.date")
        subject = box_of(page, ".mail-table tbody tr td.name")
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


def _inside(page: Page, selector: str) -> list[str]:
    """What of these elements reaches past the right edge of its card."""
    return page.eval_on_selector_all(
        selector,
        """found => found.filter(element => {
            const card = element.closest(".card") || document.querySelector("main");
            const edge = card.getBoundingClientRect().right;
            return element.getBoundingClientRect().right > edge + 1;
        }).map(element => element.textContent.trim())""",
    )


def test_the_buttons_of_a_form_wrap_on_a_phone(
    browser: Browser, settings: Settings, services: Services
) -> None:
    with opened(browser, settings, services, PHONE) as (page, base, account):
        page.goto(f"{base}/ui/accounts/{account}/compose")
        assert page.locator("main .form-actions > *").count() >= 4
        assert _inside(page, "main .form-actions > *") == []


def test_the_tick_of_a_mail_row_stands_before_its_sender_on_a_phone(
    browser: Browser, settings: Settings, services: Services
) -> None:
    with opened(browser, settings, services, PHONE) as (page, base, account):
        page.goto(f"{base}/ui/accounts/{account}/mail")
        tick = box_of(page, ".mail-table tbody tr td.tick input")
        who = box_of(page, ".mail-table tbody tr td.who")
        assert tick["x"] + tick["width"] <= who["x"]


def test_a_label_stands_above_its_value_on_a_phone(
    browser: Browser, settings: Settings, services: Services
) -> None:
    with opened(browser, settings, services, PHONE) as (page, base, account):
        page.goto(f"{base}/ui/accounts/{account}")
        label = box_of(page, "main dl.facts > dt")
        value = box_of(page, "main dl.facts > dt + dd")
        assert abs(value["x"] - label["x"]) < 1
        assert value["y"] >= label["y"] + label["height"] - 1


def test_the_head_of_a_message_fits_a_narrow_window(
    browser: Browser, settings: Settings, services: Services
) -> None:
    with opened(browser, settings, services, TABLET) as (page, base, account):
        page.goto(f"{base}/ui/accounts/{account}/mail/m1")
        width = page.evaluate("document.documentElement.scrollWidth")
        assert width <= TABLET["width"]
        reply = box_of(page, ".topbar .right a.primary")
        assert reply["x"] + reply["width"] <= TABLET["width"]


def test_the_folders_fold_away_on_a_phone(
    browser: Browser, settings: Settings, services: Services
) -> None:
    with opened(browser, settings, services, PHONE) as (page, base, account):
        page.goto(f"{base}/ui/accounts/{account}/mail")
        summary = page.locator("details.folders > summary")
        expect(summary).to_have_text("Folders · Inbox")
        inbox = page.locator('nav[aria-label="Folders"] a.active')
        expect(inbox).to_be_hidden()
        summary.click()
        expect(inbox).to_be_visible()
        expect(page.locator("details.folders > header h2")).to_be_hidden()
        assert violations(page) == []


def test_the_folders_stand_open_in_a_wide_window(
    browser: Browser, settings: Settings, services: Services
) -> None:
    with opened(browser, settings, services, WIDE) as (page, base, account):
        page.goto(f"{base}/ui/accounts/{account}/mail")
        expect(page.locator("details.folders > summary")).to_be_hidden()
        expect(page.locator('nav[aria-label="Folders"] a.active')).to_be_visible()
        expect(page.locator("details.folders > header h2")).to_have_text("Folders")


def _scrolled_head_top(page: Page) -> float:
    """Where the head of the page stands once the page is scrolled down."""
    page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
    page.wait_for_function("window.scrollY > 0")
    return page.evaluate(
        "document.querySelector('.topbar').getBoundingClientRect().top"
    )


def test_the_head_scrolls_away_on_a_phone_unless_it_holds_save(
    browser: Browser, settings: Settings, services: Services
) -> None:
    with opened(browser, settings, services, PHONE) as (page, base, account):
        page.goto(f"{base}/ui/accounts/{account}/mail")
        assert _scrolled_head_top(page) < 0
        page.goto(f"{base}/ui/settings?open=all")
        assert _scrolled_head_top(page) == 0
