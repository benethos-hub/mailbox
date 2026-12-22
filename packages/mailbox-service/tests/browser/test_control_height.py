"""One height for the controls of the normal size: a text, date or
choice field, a button and an empty list stand as high as a text field
in every browser, and the small size is 30 pixels. Under 860 px both
are 40, for a finger. The tools over the grants are small, the choice
of a role among them."""

from __future__ import annotations

from playwright.sync_api import Page, expect

from benethos_mailbox_service.assembly import Services
from benethos_mailbox_service.config import Settings
from benethos_mailbox_service.data.models import Grant

from ..conftest import ADMIN, browser_admin
from .conftest import apart, served, sign_in
from .phone_helpers import PHONE

# The controls by their size. A field of a list stands in its block,
# which is measured as a whole, and a field for a screen reader alone
# has no size to keep.
TEXT = ", ".join(
    f"input{kind}:not(.entry):not(.sr)"
    for kind in (
        ":not([type])",
        '[type="text"]',
        '[type="password"]',
        '[type="email"]',
        '[type="url"]',
    )
)
NORMAL = ", ".join(
    (
        'input[type="datetime-local"]',
        'input[type="date"]',
        "select:not(.small)",
        "button:not(.small):not(.icon-btn):not(.link):not(.item):not(.sr)",
        "a.btn:not(.small):not(.icon-btn)",
    )
)
SMALL = "button.small, a.btn.small, select.small"
# The heights of the visible controls of a page, by the size they have.
HEIGHTS = """([text, normal, small]) => {
    const seen = el => {
        const box = el.getBoundingClientRect();
        return box.width > 0 && box.height > 0;
    };
    const height = el => el.getBoundingClientRect().height;
    const of = selector => [...document.querySelectorAll(selector)]
        .filter(el => seen(el) && !el.closest(".list-block"))
        .map(el => [el.id || el.className || el.tagName, height(el)]);
    return {
        text: of(text),
        normal: of(normal),
        small: of(small),
        lists: [...document.querySelectorAll(".list-block")]
            .filter(block => seen(block) && !block.querySelector(".list-rows li"))
            .map(block => ["an empty list", height(block)]),
    };
}"""
TOOLS = """() => [...document.querySelectorAll(
    ".grant-tools button, .grant-tools select"
)].map(el => [el.id || el.textContent.trim(), el.getBoundingClientRect().height])"""


def _one_height(page: Page, small_height: float = 30) -> float:
    found = page.evaluate(HEIGHTS, [TEXT, NORMAL, SMALL])
    assert found["text"], "the page has a text field"
    field = found["text"][0][1]
    off = [
        (name, height)
        for name, height in found["text"] + found["normal"] + found["lists"]
        if abs(height - field) > 0.6
    ]
    assert not off, (field, off)
    small = [
        (name, height)
        for name, height in found["small"]
        if abs(height - small_height) > 0.6
    ]
    assert not small, small
    return field


def test_the_controls_of_a_page_stand_at_one_height(
    page: Page, settings: Settings, services: Services
) -> None:
    apart(
        services.roles.create_role,
        ADMIN,
        "readers",
        [Grant(accounts=["*"], allow=["mail.read"])],
    )
    with served(settings, services) as base:
        sign_in(page, base, *apart(browser_admin, services))
        page.goto(f"{base}/ui/roles/new")
        page.locator("summary", has_text="Limits").first.click()
        expect(page.locator("#f-g0_expires")).to_be_visible()
        _one_height(page)
        for path in ("/ui/users/new", "/ui/settings?open=all", "/ui/audit"):
            page.goto(f"{base}{path}")
            _one_height(page)


def test_in_a_narrow_window_every_control_is_40_pixels_high(
    page: Page, settings: Settings, services: Services
) -> None:
    """A finger needs 40 px: the small controls had them, those of the
    normal size stood 1.5 px lower beside them, and an empty list 2 px
    higher."""
    page.set_viewport_size(PHONE)
    with served(settings, services) as base:
        sign_in(page, base, *apart(browser_admin, services))
        for path in ("/ui/users/new", "/ui/settings?open=all", "/ui/audit"):
            page.goto(f"{base}{path}")
            assert abs(_one_height(page, small_height=40) - 40) <= 0.6, path


def test_the_tools_over_the_grants_are_small(
    page: Page, settings: Settings, services: Services
) -> None:
    apart(
        services.roles.create_role,
        ADMIN,
        "readers",
        [Grant(accounts=["*"], allow=["mail.read"])],
    )
    with served(settings, services) as base:
        sign_in(page, base, *apart(browser_admin, services))
        page.goto(f"{base}/ui/users/new")
        tools = page.evaluate(TOOLS)
        assert any(name == "f-load" for name, _ in tools), tools
        assert all(abs(height - 30) <= 0.6 for _, height in tools), tools
