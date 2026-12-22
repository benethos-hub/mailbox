"""Room for a finger: in a narrow window and on a touch screen an icon
or small button is at least 40 px each way, a tick box 20 px, and the
pencil and the bin of a row stand apart."""

from __future__ import annotations

from playwright.sync_api import Browser, Page

from benethos_mailbox_service.assembly import Services
from benethos_mailbox_service.config import Settings
from benethos_mailbox_service.data.models import Folder

from ..conftest import memory_of
from .phone_helpers import PHONE, box_of, opened

SMALL = ":is(.topbar, main) :is(.icon-btn, button.small, .btn.small)"


def _sizes(page: Page, selector: str) -> list[tuple[float, float]]:
    """The width and height of every element in view the selector finds."""
    return page.eval_on_selector_all(
        selector,
        """found => found.filter(element => element.offsetParent !== null)
            .map(element => element.getBoundingClientRect())
            .map(box => [box.width, box.height])""",
    )


def test_a_finger_finds_room_on_a_phone(
    browser: Browser, settings: Settings, services: Services
) -> None:
    with opened(browser, settings, services, PHONE) as (page, base, account):
        memory_of(services, account).folders.append(
            Folder(id="projects", name="Projects")
        )
        page.goto(f"{base}/ui/accounts/{account}/mail?folder=projects")
        page.locator("details.folders > summary").click()
        small = _sizes(page, SMALL)
        assert small and all(w >= 40 and h >= 40 for w, h in small), small
        ticks = _sizes(page, 'main input[type="checkbox"]:not(.sr)')
        assert ticks and all(w >= 20 and h >= 20 for w, h in ticks), ticks
        pencil = box_of(page, ".folder-actions [data-toggle]")
        trash = box_of(page, ".folder-actions form button")
        assert trash["x"] - (pencil["x"] + pencil["width"]) >= 8


def test_a_tick_box_keeps_its_size_beside_words_that_wrap(
    browser: Browser, settings: Settings, services: Services
) -> None:
    """The rights of a grant and the events of a webhook have words that
    wrap at 390 px. Their tick boxes were squeezed down to 8 px wide."""
    with opened(browser, settings, services, PHONE) as (page, base, _):
        for path in ("/ui/roles/new", "/ui/webhooks/new"):
            page.goto(f"{base}{path}")
            ticks = _sizes(page, 'main input:is([type="checkbox"], [type="radio"])')
            assert ticks, path
            assert all(w >= 19.5 and h >= 19.5 for w, h in ticks), (path, ticks)
