"""The main pages in a narrow window, at 390 px and at 700 px, between
the phone and the desktop: no page is wider than the window, and no
control reaches past its card. A table that scrolls sideways may hold
more than its card shows."""

from __future__ import annotations

import pytest
from playwright.sync_api import Browser

from benethos_mailbox_service.assembly import Services
from benethos_mailbox_service.config import Settings

from ..conftest import ADMIN, memory_of
from .phone_helpers import opened

# Every control the person uses, outside a table that scrolls, whose
# box leaves its card or the window.
_CUT = """() => {
  const width = document.documentElement.clientWidth;
  const controls = ":is(.topbar, main) :is(button, a.btn, input, select, textarea)";
  return [...document.querySelectorAll(controls)].filter(control => {
    const box = control.getBoundingClientRect();
    if (!box.width || !box.height || control.closest(".table-scroll")) return false;
    const card = (control.closest(".card") || document.body).getBoundingClientRect();
    const right = Math.min(width, card.right), left = Math.max(0, card.left);
    return box.right > right + 1 || box.left < left - 1;
  }).map(control => (control.textContent || control.name || control.id).trim());
}"""


@pytest.mark.parametrize("width", [390, 700])
def test_no_control_is_cut_by_its_card_in_a_narrow_window(
    browser: Browser, settings: Settings, services: Services, width: int
) -> None:
    viewport = {"width": width, "height": 844}
    with opened(browser, settings, services, viewport) as (page, base, account):
        admin = services.auth.user_named("admin")
        assert admin is not None
        mine = f"/ui/users/{admin.id}"
        mail = f"/ui/accounts/{account}"
        pages = [
            "/ui",
            "/ui/accounts",
            "/ui/accounts/new",
            mail,
            f"{mail}/mail",
            f"{mail}/mail/m1",
            f"{mail}/compose",
            f"{mail}/outbox",
            "/ui/users",
            "/ui/users/new",
            mine,
            f"{mine}?tab=access",
            f"{mine}?tab=settings",
            "/ui/roles",
            "/ui/roles/new",
            "/ui/settings?open=all",
            "/ui/log",
            "/ui/audit",
            "/ui/sends",
            "/ui/webhooks",
            "/ui/webhooks/new",
            "/ui/second-factor",
        ]
        cut = {}
        for path in pages:
            answer = page.goto(f"{base}{path}")
            assert answer is not None and answer.ok, path
            wider = page.evaluate("document.documentElement.scrollWidth") > width
            found = page.evaluate(_CUT)
            if wider or found:
                cut[path] = found or ["the page is wider than the window"]
        assert cut == {}


@pytest.mark.parametrize("width", [390, 1280])
def test_one_long_word_keeps_the_page_as_wide_as_the_window(
    browser: Browser, settings: Settings, services: Services, width: int
) -> None:
    """The sender writes the subject, and a name may be as long."""
    word = "x" * 180
    viewport = {"width": width, "height": 844}
    with opened(browser, settings, services, viewport) as (page, base, account):
        for message in memory_of(services, account).messages:
            message.subject = word
        user = services.users.create_user(ADMIN, word, [], [], description=word)
        services.roles.create_role(ADMIN, word, [], [])
        wide = {}
        for path in (
            f"/ui/accounts/{account}/mail/m1",
            f"/ui/accounts/{account}/mail",
            f"/ui/users/{user.id}?tab=rights",
            f"/ui/roles/{word}",
            "/ui/users",
        ):
            answer = page.goto(f"{base}{path}")
            assert answer is not None and answer.ok, path
            found = page.evaluate("document.documentElement.scrollWidth")
            if found > width:
                wide[path] = found
        assert wide == {}
