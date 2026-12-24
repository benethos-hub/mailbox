"""The look every page shares, measured in a browser: what the page
tests cannot see, since the stylesheet decides it."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
from playwright.sync_api import Locator, Page, expect

from benethos_mailbox_service.assembly import Services, create_app
from benethos_mailbox_service.config import Settings
from benethos_mailbox_service.data.models import Grant, ProviderType

from ..conftest import ADMIN, browser_admin, browser_user, create_account
from ..ui_helpers import queue_mail
from ..ui_helpers import sign_in as ui_sign_in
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
    services.roles.create_role(
        ADMIN, "readers", [Grant(accounts=["*"], allow=["drafts"])]
    )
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


def _heights(controls: Locator) -> set[float]:
    found = set()
    for i in range(controls.count()):
        box = controls.nth(i).bounding_box()
        if box is not None:
            found.add(round(box["height"], 1))
    return found


def test_controls_side_by_side_are_alike_in_form(
    page: Page, settings: Settings, services: Services
) -> None:
    """Height, font size and spacing alike, colour free: the batch bars
    of users, tokens and messages, and the forms at a row."""
    name, password = apart(lambda: browser_user(services, service=["admin"]))
    user = services.auth.user_named(name)
    assert user is not None
    for token in ("one", "two"):
        apart(services.auth.issue_token, user.id, token)
    account = apart(
        create_account, services.accounts, ProviderType.MEMORY, "me@example.com"
    )
    controls = "select, button:not(.icon-btn), .btn"
    with served(settings, services) as base:
        sign_in(page, base, name, password)
        heights: set[float] = set()
        page.goto(f"{base}/ui/users")
        page.select_option("#f-users-action", "disable")
        heights |= _heights(page.locator(f"#users-batch :is({controls})"))
        page.goto(f"{base}/ui/users/{user.id}?tab=access")
        heights |= _heights(page.locator(f"#tokens-batch :is({controls})"))
        page.get_by_role("button", name="New token").click()
        heights |= _heights(page.locator(f"#new-token .form-actions :is({controls})"))
        page.goto(f"{base}/ui/accounts/{account.id}/mail")
        page.select_option("#f-batch-action", "move")
        heights |= _heights(page.locator(f"#batch :is({controls})"))
        assert len(heights) == 1, heights
        # A bar of fields alone puts Show beside its field.
        page.goto(f"{base}/ui/accounts/{account.id}/outbox")
        state = page.locator(".filter-bar select")
        show = page.locator(".filter-bar").get_by_role("button", name="Show")
        assert _bottom(show) == _bottom(state)


def test_the_list_part_is_one_framed_block(
    page: Page, settings: Settings, services: Services
) -> None:
    name, password = apart(lambda: browser_user(services, service=["attach.own"]))
    user = services.auth.user_named(name)
    assert user is not None
    shared = "https://files.example.org/shared/"
    services.repositories.users.save(user.model_copy(update={"attach_urls": [shared]}))
    with served(settings, services) as base:
        sign_in(page, base, name, password)
        page.goto(f"{base}/ui/users/{user.id}?tab=settings")
        block = page.locator(".list-block")
        row = block.locator("[data-list-row]").first
        entry = row.locator("input")
        new = page.locator("#f-urls-new")
        frame = "e => getComputedStyle(e).borderTopColor"
        assert entry.evaluate(frame) == "rgba(0, 0, 0, 0)"
        new.focus()
        assert new.evaluate(frame) != "rgba(0, 0, 0, 0)"
        # The bin at the row's end, the new entry the block's last row.
        edge = block.bounding_box()
        assert edge is not None
        bin_box = row.get_by_role("button", name=f"Remove {shared}").bounding_box()
        assert bin_box is not None
        assert edge["x"] + edge["width"] - (bin_box["x"] + bin_box["width"]) < 8
        assert _bottom(block) - _bottom(new) < 8


def test_a_dialog_in_dark_mode_takes_the_dark_veil_and_shadow(
    page: Page, settings: Settings, services: Services
) -> None:
    other = services.users.create_user(ADMIN, "anna", [], [])
    page.emulate_media(color_scheme="dark")
    with served(settings, services) as base:
        sign_in(page, base, *apart(browser_admin, services))
        page.goto(f"{base}/ui/users/{other.id}")
        page.get_by_role("button", name="Delete user").click()
        dialog = page.locator("dialog#confirm")
        dialog.wait_for(state="visible")
        veil = dialog.evaluate("e => getComputedStyle(e, '::backdrop').backgroundColor")
        shadow = dialog.evaluate("e => getComputedStyle(e).boxShadow")
        assert veil == "rgba(0, 0, 0, 0.65)", veil
        assert "rgba(0, 0, 0, 0.6)" in shadow, shadow


def test_the_question_carries_its_sentence_its_icon_and_a_way_back(
    page: Page, settings: Settings, services: Services
) -> None:
    other = services.users.create_user(ADMIN, "anna", [], [])
    account = apart(
        create_account, services.accounts, ProviderType.MEMORY, "me@example.com"
    )
    admin = apart(browser_admin, services)
    # A send in the outbox, queued as the page tests queue it.
    client = TestClient(create_app(settings, services))
    ui_sign_in(client, *admin)
    later = (datetime.now(UTC) + timedelta(days=2)).strftime("%Y-%m-%dT%H:%M")
    queue_mail(client, account.id, send_at=later)
    with served(settings, services) as base:
        sign_in(page, base, *admin)
        page.goto(f"{base}/ui/users/{other.id}")
        page.get_by_role("button", name="Delete user").click()
        dialog = page.locator("dialog#confirm")
        expect(dialog).to_be_visible()
        # A screen reader hears the sentence as well as the heading.
        assert dialog.get_attribute("aria-describedby") == "confirm-text"
        ok = dialog.locator("#confirm-ok")
        expect(ok.locator('svg.i use[href$="#trash"]')).to_have_count(1)
        expect(ok).to_contain_text("Delete user")
        expect(dialog.locator("#confirm-cancel")).to_have_text("Cancel")
        dialog.locator("#confirm-cancel").click()
        page.goto(f"{base}/ui/accounts/{account.id}/outbox")
        page.get_by_role("button", name="Cancel the send to").click()
        expect(dialog).to_be_visible()
        # The action is a Cancel itself: the way back says so.
        expect(dialog.locator("#confirm-cancel")).to_have_text("Keep it")
        expect(ok).to_contain_text("Cancel send")
        dialog.locator("#confirm-cancel").click()
        expect(dialog).to_be_hidden()
        expect(page.get_by_role("button", name="Cancel the send to")).to_be_visible()


# The colour a control is painted in at rest, and that of red on the page.
COLOURS = """([selector]) => {
    const probe = document.createElement("span");
    probe.style.color = "var(--bad)";
    document.body.append(probe);
    const bad = getComputedStyle(probe).color;
    probe.remove();
    const of = name => getComputedStyle(document.querySelector(name)).color;
    return [bad, of(selector), of('button.icon-btn:not(.danger)')];
}"""


def test_an_icon_button_that_removes_is_red_at_rest(
    page: Page, settings: Settings, services: Services
) -> None:
    """Delete for good in the head of a mail was grey like every icon
    button until pointed at, and never red on a touch screen."""
    account = apart(
        create_account, services.accounts, ProviderType.MEMORY, "me@example.com"
    )
    with served(settings, services) as base:
        sign_in(page, base, *apart(browser_admin, services))
        page.goto(f"{base}/ui/accounts/{account.id}/mail")
        page.locator('a[href*="/mail/m"][href*="list="]').first.click()
        page.locator('button[aria-label="Delete for good"]').wait_for()
        page.mouse.move(0, 0)
        bad, purge, quiet = page.evaluate(
            COLOURS, ['button.icon-btn.danger[aria-label="Delete for good"]']
        )
        assert purge == bad
        assert quiet != bad
