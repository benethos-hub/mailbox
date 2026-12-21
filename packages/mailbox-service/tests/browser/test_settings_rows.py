"""The rows of the page Settings in a browser: a line between two
settings of a group, and the labels in a column of one width, so the
values line up from card to card. The search in the page finds what the
search of the service finds."""

from __future__ import annotations

from playwright.sync_api import Page

from benethos_mailbox_service.assembly import Services
from benethos_mailbox_service.config import Settings

from ..conftest import browser_admin
from .conftest import apart, served, sign_in, violations


def test_a_line_between_two_settings_and_the_values_in_one_column(
    page: Page, settings: Settings, services: Services
) -> None:
    with served(settings, services) as base:
        sign_in(page, base, *apart(browser_admin, services))
        page.goto(f"{base}/ui/settings?open=all")
        lines = page.eval_on_selector_all(
            "#group-retention dl.facts > dt",
            "dts => dts.map(dt => getComputedStyle(dt).borderTopWidth)",
        )
        assert lines[0] == "0px" and lines[1] != "0px", lines
        starts = page.eval_on_selector_all(
            "dl.facts.settings > dd:first-of-type",
            "dds => dds.map(dd => Math.round(dd.getBoundingClientRect().left))",
        )
        assert len(starts) == 9 and len(set(starts)) == 1, starts
        assert violations(page) == []


ROWS = """rows => rows
    .filter(row => !row.hidden && !row.closest("details.card").hidden)
    .map(row => row.textContent.trim())"""


def test_the_search_in_the_page_finds_what_the_service_finds(
    page: Page, settings: Settings, services: Services
) -> None:
    with served(settings, services) as base:
        sign_in(page, base, *apart(browser_admin, services))
        for wanted in ("default", "changed", "saved", "10", "kept", "audit", "imap"):
            page.goto(f"{base}/ui/settings?q={wanted}")
            found = page.eval_on_selector_all("dl.facts.settings > dt", ROWS)
            page.goto(f"{base}/ui/settings")
            page.fill('input[name="q"]', wanted)
            narrowed = page.eval_on_selector_all("dl.facts.settings > dt", ROWS)
            assert narrowed == found, wanted
            if wanted == "10":
                assert found, "a value in a field is found"
