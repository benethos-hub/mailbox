"""The limits of a grant in a browser: the two single values side by
side at one height, an empty list as high as a field, and each list on
a row of its own, so a list that grows moves only what stands under
it."""

from __future__ import annotations

from playwright.sync_api import Page, expect

from benethos_mailbox_service.assembly import Services
from benethos_mailbox_service.config import Settings

from ..conftest import browser_admin
from .conftest import apart, served, sign_in

# A control by its id, a list by the block around its new entry.
BOXES = """ids => ids.map(id => {
    const one = document.querySelector(id);
    const box = (one.closest(".list-block") || one).getBoundingClientRect();
    return [Math.round(box.top), Math.round(box.bottom), Math.round(box.height)];
})"""
CONTROLS = [
    "#f-g0_max",
    "#f-g0_expires",
    "#f-g0-folders-new",
    "#f-g0-recipients-new",
]
FIELDS = """ids => ids.map(id => {
    const box = document.querySelector(id).closest(".field").getBoundingClientRect();
    return [Math.round(box.top), Math.round(box.bottom)];
})"""


def test_the_limits_stand_at_one_height_and_a_list_on_its_own_row(
    page: Page, settings: Settings, services: Services
) -> None:
    with served(settings, services) as base:
        sign_in(page, base, *apart(browser_admin, services))
        page.goto(f"{base}/ui/roles/new")
        page.locator("summary", has_text="Limits").first.click()
        expect(page.locator("#f-g0_max")).to_be_visible()
        boxes = page.evaluate(BOXES, CONTROLS)
        heights = [height for _, _, height in boxes]
        assert max(heights) - min(heights) <= 1, heights
        # The two single values in the first row, side by side.
        assert boxes[0][0] == boxes[1][0], boxes
        for folder in ("inbox", "Projects", "Archive"):
            page.fill("#f-g0-folders-new", folder)
            page.keyboard.press("Enter")
        fields = page.evaluate(FIELDS, CONTROLS)
        maximum, expires, folders, recipients = fields
        # No field beside the list that grew, the next one under it.
        assert maximum[1] <= folders[0] and expires[1] <= folders[0], fields
        assert recipients[0] >= folders[1], fields
