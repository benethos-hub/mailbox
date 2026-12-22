"""What the tests of a narrow window share: a signed-in page of a width,
with an account whose mail has long subjects, and the box of an
element."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

from playwright.sync_api import Browser, Page

from benethos_mailbox_service.assembly import Services
from benethos_mailbox_service.config import Settings
from benethos_mailbox_service.data.models import ProviderType

from ..conftest import browser_admin, create_account, memory_of
from .conftest import apart, recording, served, sign_in

PHONE = {"width": 390, "height": 844}
TABLET = {"width": 600, "height": 844}
WIDE = {"width": 1280, "height": 800}


@contextmanager
def opened(
    browser: Browser, settings: Settings, services: Services, viewport: dict[str, int]
) -> Iterator[tuple[Page, str, str]]:
    """A signed-in page of this width, its base and an account with mail."""
    account = apart(
        create_account, services.accounts, ProviderType.MEMORY, "me@example.com"
    )
    for message in memory_of(services, account.id).messages:
        message.subject = "A subject that goes on for a while " * 3
        message.snippet = "The first words of the text, and more of them " * 4
    context = recording(browser, viewport=viewport)
    page = context.new_page()
    try:
        with served(settings, services) as base:
            sign_in(page, base, *apart(browser_admin, services))
            yield page, base, account.id
    finally:
        context.close()


def box_of(page: Page, selector: str) -> dict[str, float]:
    box = page.locator(selector).first.bounding_box()
    assert box is not None, selector
    return box
