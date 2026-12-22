"""An icon's word where no tooltip shows: in a narrow window an icon
that stands for its button shows its word beside it, but the four plain
on their own, pencil, bin, plus and envelope (docs/mailbox-service/ui/look.md)."""

from __future__ import annotations

from playwright.sync_api import Browser, Page, expect

from benethos_mailbox_service.assembly import Services
from benethos_mailbox_service.config import Settings

from ..conftest import ADMIN
from .phone_helpers import PHONE, WIDE, opened

PLAIN = ("pencil", "trash", "plus-lg", "envelope")


def _shown_bare(page: Page) -> list[str]:
    """The icon buttons in view whose word does not show, by their icon."""
    return page.eval_on_selector_all(
        ".topbar .icon-btn, main .icon-btn",
        """buttons => buttons.filter(button => button.offsetParent !== null)
            .filter(button => {
                const word = button.querySelector(".word");
                return !word || getComputedStyle(word).display === "none";
            })
            .map(button => button.querySelector("use").getAttribute("href"))
            .map(href => href.split("#")[1])""",
    )


def test_an_icon_shows_its_word_in_a_narrow_window(
    browser: Browser, settings: Settings, services: Services
) -> None:
    with opened(browser, settings, services, PHONE) as (page, base, account):
        admin = services.auth.user_named("admin")
        assert admin is not None
        services.tokens.create_token(ADMIN, admin.id, "laptop")
        page.goto(f"{base}/ui/accounts/{account}/mail/m1")
        expect(
            page.locator(
                ".topbar .icon-btn .word, main .icon-btn .word", has_text="Forward"
            )
        ).to_be_visible()
        assert [name for name in _shown_bare(page) if name not in PLAIN] == []
        page.goto(f"{base}/ui/users/{admin.id}?tab=access")
        expect(
            page.locator(
                ".topbar .icon-btn .word, main .icon-btn .word", has_text="Revoke"
            )
        ).to_be_visible()
        assert [name for name in _shown_bare(page) if name not in PLAIN] == []


def test_an_icon_stands_alone_in_a_wide_window(
    browser: Browser, settings: Settings, services: Services
) -> None:
    with opened(browser, settings, services, WIDE) as (page, base, account):
        page.goto(f"{base}/ui/accounts/{account}/mail/m1")
        expect(
            page.locator(
                ".topbar .icon-btn .word, main .icon-btn .word", has_text="Forward"
            )
        ).to_be_hidden()
