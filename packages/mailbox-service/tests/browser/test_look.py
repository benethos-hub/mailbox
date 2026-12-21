"""The look every page shares, measured in a browser: what the page
tests cannot see, since the stylesheet decides it."""

from __future__ import annotations

from playwright.sync_api import Locator, Page

from benethos_mailbox_service.assembly import Services
from benethos_mailbox_service.config import Settings
from benethos_mailbox_service.data.models import Grant

from ..conftest import ADMIN, browser_admin, browser_user
from .conftest import apart, served, sign_in


def _top(locator: Locator) -> float:
    box = locator.bounding_box()
    assert box is not None
    return box["y"]


def _bottom(locator: Locator) -> float:
    box = locator.bounding_box()
    assert box is not None
    return box["y"] + box["height"]


def test_cards_in_a_form_and_fields_outside_a_grid_keep_their_distance(
    page: Page, settings: Settings, services: Services
) -> None:
    name, password = apart(lambda: browser_user(services, service=["admin"]))
    services.roles.create_role(ADMIN, "readers", [Grant(accounts=[], allow=["drafts"])])
    with served(settings, services) as base:
        sign_in(page, base, name, password)
        page.goto(f"{base}/ui/users/new")
        cards = page.locator("main > form > section.card")
        gap = _top(cards.nth(1)) - _bottom(cards.nth(0))
        assert gap == 16, gap
        card = cards.nth(0)
        grid = card.locator(".form-grid")
        roles = card.locator(".body > .field").first
        assert _top(roles) - _bottom(grid) == 12


def test_the_head_of_a_folding_card_is_a_card_s_head(
    page: Page, settings: Settings, services: Services
) -> None:
    page.set_viewport_size({"width": 390, "height": 844})
    with served(settings, services) as base:
        sign_in(page, base, *apart(browser_admin, services))
        page.goto(f"{base}/ui/settings")
        head = page.locator("summary.card-summary").first
        meta = head.locator(".meta")
        assert meta.evaluate("e => getComputedStyle(e).fontSize") == "13px"
        muted = page.evaluate(
            "getComputedStyle(document.body).getPropertyValue('--text-muted')"
        )
        probe = page.evaluate(
            """c => { const e = document.createElement('span');
            e.style.color = c; document.body.append(e);
            const v = getComputedStyle(e).color; e.remove(); return v }""",
            muted.strip(),
        )
        assert meta.evaluate("e => getComputedStyle(e).color") == probe
        # On a phone the description stands on a line of its own.
        assert _top(meta) >= _bottom(head.locator("h2"))
