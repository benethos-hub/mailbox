"""A row follows the element that leads it: beside a field or a main
button of the normal size no button is small. Checked on the pages that
had one: the head and the keywords of a message, the password form and
the page Settings. Icon buttons keep their size."""

from __future__ import annotations

from playwright.sync_api import Browser, Page

from benethos_mailbox_service.assembly import Services
from benethos_mailbox_service.config import Settings
from benethos_mailbox_service.data.models import ProviderType
from benethos_mailbox_service.domain.activity import HOST

from ..conftest import browser_admin, create_account
from .conftest import apart, served, sign_in
from .phone_helpers import PHONE, opened

# Small buttons with a word that stand on one line beside a control of
# the normal size, in the same row.
MIXED = """() => {
    const seen = el => {
        const box = el.getBoundingClientRect();
        return box.width > 0 && box.height > 0;
    };
    const middle = el => {
        const box = el.getBoundingClientRect();
        return box.top + box.height / 2;
    };
    const normal = [...document.querySelectorAll(
        'input:not([type="checkbox"]):not([type="radio"]):not([type="hidden"]), '
        + 'select:not(.small), '
        + 'button:not(.small):not(.icon-btn):not(.link):not(.item):not(.sr), '
        + 'a.btn:not(.small):not(.icon-btn)'
    )].filter(seen);
    const small = [...document.querySelectorAll(
        "button.small:not(.icon-btn), a.btn.small:not(.icon-btn)"
    )].filter(seen);
    const rows = ".toolbar, .with-button, .setting-field, .right";
    return small.flatMap(one => {
        const row = one.closest(rows);
        if (!row) return [];
        const beside = normal.filter(other =>
            row.contains(other) && Math.abs(middle(other) - middle(one)) < 8);
        return beside.length ? [one.textContent.trim()] : [];
    });
}"""


def test_no_small_button_stands_beside_a_normal_control(
    page: Page, settings: Settings, services: Services
) -> None:
    account = apart(
        create_account, services.accounts, ProviderType.MEMORY, "me@example.com"
    )
    # A choice off its default, so its row offers Reset to default beside
    # the field: the rows with a number have their rule between the two.
    live = services.settings.live
    apart(live.take_once)
    apart(live.set, "log_level", "warning", HOST)
    with served(settings, services) as base:
        sign_in(page, base, *apart(browser_admin, services))
        # A message in the middle of its folder, with Newer and Older.
        page.goto(f"{base}/ui/accounts/{account.id}/mail")
        links = page.eval_on_selector_all(
            'a[href*="/mail/m"][href*="list="]', "all => all.map(a => a.href)"
        )
        mail = links[len(links) // 2]
        found = {}
        for url in (mail, f"{base}/ui/password", f"{base}/ui/settings?open=all"):
            page.goto(url)
            found[url] = page.evaluate(MIXED)
        page.goto(mail)
        assert page.locator("a.btn", has_text="Older").count() == 1
        assert not any(found.values()), found
        page.goto(f"{base}/ui/settings?open=all")
        assert page.locator(
            '[data-setting="log_level"] button[data-reset]'
        ).is_visible()


def test_delete_for_good_stands_as_high_as_the_buttons_beside_it(
    page: Page, settings: Settings, services: Services
) -> None:
    """In the head of a message the one red icon stands among buttons of
    the normal size: Newer, Older and Reply. It takes their height, and
    is at least as wide."""
    account = apart(
        create_account, services.accounts, ProviderType.MEMORY, "me@example.com"
    )
    with served(settings, services) as base:
        sign_in(page, base, *apart(browser_admin, services))
        page.goto(f"{base}/ui/accounts/{account.id}/mail")
        links = page.eval_on_selector_all(
            'a[href*="/mail/m"][href*="list="]', "all => all.map(a => a.href)"
        )
        page.goto(links[len(links) // 2])
        purge = page.locator('button[aria-label="Delete for good"]').bounding_box()
        newer = page.locator("a.btn", has_text="Newer").bounding_box()
        assert purge and newer
        assert abs(purge["height"] - newer["height"]) < 0.5
        assert purge["width"] >= purge["height"] - 0.5


# How far the icon and the word of each control with an icon stand from
# the middle of its box, in pixels.
OFF_MIDDLE = """() => [...document.querySelectorAll('a.btn .i, button .i')]
    .filter(icon => icon.getBoundingClientRect().height > 0)
    .flatMap(icon => {
        const control = icon.closest('a, button');
        const box = control.getBoundingClientRect();
        const middle = box.top + box.height / 2;
        const word = control.querySelector('.word');
        return [icon, word].filter(Boolean).map(part => {
            const own = part.getBoundingClientRect();
            return [control.getAttribute('aria-label') || control.textContent.trim(),
                Math.abs(own.top + own.height / 2 - middle)];
        });
    })"""


def test_a_link_holds_its_words_in_the_middle_as_a_button(
    browser: Browser, settings: Settings, services: Services
) -> None:
    """In a narrow window a small control is 40 px high. A link that
    looks like a button kept its words at the top, 4 px above those of
    the buttons beside it in the head of a message."""
    with opened(browser, settings, services, PHONE) as (page, base, account):
        page.goto(f"{base}/ui/accounts/{account}/mail")
        links = page.eval_on_selector_all(
            'a[href*="/mail/m"][href*="list="]', "all => all.map(a => a.href)"
        )
        page.goto(links[len(links) // 2])
        off = page.evaluate(OFF_MIDDLE)
        assert any(name == "Reply to all" for name, _ in off)
        assert [(name, gap) for name, gap in off if gap > 1.5] == []
