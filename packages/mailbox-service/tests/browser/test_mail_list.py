"""How the rows of a mail list stand on a screen of 1280 px."""

from __future__ import annotations

from playwright.sync_api import Browser

from benethos_mailbox_service.assembly import Services
from benethos_mailbox_service.config import Settings
from benethos_mailbox_service.data.models import Address, ProviderType

from ..conftest import browser_admin, create_account, memory_of
from .conftest import apart, recording, served, sign_in, violations

# Two lines of text and the padding of a cell, with room to spare: a row
# that wraps a long subject, snippet or name to a third line is higher.
TWO_LINES = 64


def test_a_mail_row_keeps_to_two_lines_at_1280_px(
    browser: Browser, settings: Settings, services: Services
) -> None:
    account = apart(
        create_account, services.accounts, ProviderType.MEMORY, "me@example.com"
    )
    for message in memory_of(services, account.id).messages:
        message.sender = Address(
            email="someone.with.a.long.address@example.org",
            name="Someone With A Rather Long Display Name",
        )
        message.subject = "A subject that goes on " * 6
        message.snippet = "The first words of the text, and many more of them " * 6
    context = recording(browser, viewport={"width": 1280, "height": 800})
    page = context.new_page()
    try:
        with served(settings, services) as base:
            sign_in(page, base, *apart(browser_admin, services))
            page.goto(f"{base}/ui/accounts/{account.id}/mail")
            heights = page.eval_on_selector_all(
                "tbody tr", "rows => rows.map(r => r.getBoundingClientRect().height)"
            )
            assert heights
            assert max(heights) <= TWO_LINES, heights
            assert violations(page) == []
    finally:
        context.close()
