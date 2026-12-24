"""Tables on a phone, 390 px wide: the actions of a row stay in view at
the right edge, a shadow says that the table goes on, and the scrolling
block is reached by the keyboard under a name. A row of the log and of
the audit is a block."""

from __future__ import annotations

import logging
from typing import Literal

import pytest
from playwright.sync_api import Browser, Page, expect

from benethos_mailbox_service.assembly import Services
from benethos_mailbox_service.config import Settings

from .phone_helpers import PHONE, WIDE, box_of, opened
from .pixel_helpers import painted


def test_the_actions_of_a_row_stay_in_view_on_a_phone(
    browser: Browser, settings: Settings, services: Services
) -> None:
    with opened(browser, settings, services, PHONE) as (page, base, _):
        page.goto(f"{base}/ui/accounts")
        block = page.locator(".table-scroll").first
        expect(block).to_have_attribute("tabindex", "0")
        expect(block).to_have_attribute("aria-label", "1 account, scrolls sideways")
        expect(block).to_have_class("table-scroll more")
        mail = box_of(page, "td.actions a")
        assert mail["x"] + mail["width"] <= PHONE["width"]
        expect(page.locator("th", has_text="Credentials")).to_be_hidden()
        block.evaluate("el => { el.scrollLeft = el.scrollWidth; }")
        expect(block).to_have_class("table-scroll")


@pytest.mark.parametrize(("scheme", "least"), [("light", 16), ("dark", 12)])
def test_the_shadow_beside_the_actions_is_painted(
    browser: Browser,
    settings: Settings,
    services: Services,
    scheme: Literal["light", "dark"],
    least: int,
) -> None:
    """Not the class alone: the pixels beside the actions are darker while
    the table goes on, in every browser. Chromium paints no box-shadow on
    a cell of a collapsed table."""
    with opened(browser, settings, services, PHONE) as (page, base, _):
        page.emulate_media(color_scheme=scheme)
        page.goto(f"{base}/ui/accounts")
        cell = box_of(page, "main tbody td.actions")
        # Under the text of the row: a light letter would count as well.
        beside = (cell["x"] - 12, cell["y"] + cell["height"] - 6, 12, 4)
        shaded = painted(page, *beside)
        page.eval_on_selector(".table-scroll", "el => el.classList.remove('more')")
        plain = painted(page, *beside)
        assert shaded.darker_than(plain) >= least


def test_a_table_that_fits_is_no_stop_of_the_keyboard(
    browser: Browser, settings: Settings, services: Services
) -> None:
    with opened(browser, settings, services, WIDE) as (page, base, _):
        page.goto(f"{base}/ui/accounts")
        block = page.locator(".table-scroll").first
        expect(block).not_to_have_attribute("tabindex", "0")
        expect(page.locator("th", has_text="Credentials")).to_be_visible()


def _a_block(page: Page) -> None:
    """The first row of the page's table as a block: nothing to scroll,
    the time and its tag on a line, the rest below."""
    block = page.locator(".table-scroll").first
    assert block.evaluate("el => el.scrollWidth <= el.clientWidth")
    when = box_of(page, "main tbody tr td.date")
    tag = box_of(page, "main tbody tr td.lead .tag")
    rest = box_of(page, "main tbody tr td:not(.date):not(.lead)")
    assert abs(when["y"] - tag["y"]) < 8
    assert rest["y"] >= when["y"] + when["height"] - 1


def test_a_row_of_the_log_and_the_audit_is_a_block_on_a_phone(
    browser: Browser, settings: Settings, services: Services
) -> None:
    with opened(browser, settings, services, PHONE) as (page, base, _):
        services.log._book.emit(
            logging.LogRecord(
                "benethos_mailbox_service.domain.users",
                logging.WARNING,
                __file__,
                1,
                "a line of the log that goes on for a while " * 4,
                None,
                None,
            )
        )
        for path in ("/ui/log", "/ui/audit"):
            page.goto(f"{base}{path}")
            _a_block(page)


def _colour(page: Page, selector: str) -> tuple[int, int, int]:
    """The colour painted just inside the corner of the first match."""
    box = box_of(page, selector)
    return painted(page, box["x"] + 2, box["y"] + 2, 1, 1).rows[0][0]


# Under 560 px a row of the audit is a block, without the column.
@pytest.mark.parametrize(
    ("width", "paths"),
    [
        (PHONE, ("/ui/accounts",)),
        ({"width": 700, "height": 900}, ("/ui/accounts", "/ui/audit")),
    ],
)
def test_the_sticky_actions_take_the_colour_of_their_row(
    browser: Browser,
    settings: Settings,
    services: Services,
    width: dict[str, int],
    paths: tuple[str, ...],
) -> None:
    """The cell that stays covers what scrolls under it, tinted as the
    head of the table and as a row under the pointer."""
    with opened(browser, settings, services, width) as (page, base, _):
        for path in paths:
            page.goto(f"{base}{path}")
            head = _colour(page, "main thead th:first-child")
            assert _colour(page, "main thead th.actions") == head, path
            page.hover("main tbody tr:first-child td:first-child")
            row = _colour(page, "main tbody tr:first-child td:first-child")
            actions = "main tbody tr:first-child td.actions"
            assert _colour(page, actions) == row, path


def test_the_actions_of_the_audit_leave_its_outcome_in_view(
    browser: Browser, settings: Settings, services: Services
) -> None:
    """At 700 px the cell that stays at the right edge took a third of the
    audit with the words of its one button and covered the column
    Outcome. The button there has a shorter word."""
    with opened(browser, settings, services, {"width": 700, "height": 900}) as (
        page,
        base,
        _,
    ):
        page.goto(f"{base}/ui/audit")
        outcome = page.locator("main thead th", has_text="Outcome").bounding_box()
        actions = box_of(page, "main thead th.actions")
        assert outcome
        assert outcome["x"] + outcome["width"] <= actions["x"] + 0.5
        expect(page.locator("main td.actions .word").first).to_have_text("This record")
