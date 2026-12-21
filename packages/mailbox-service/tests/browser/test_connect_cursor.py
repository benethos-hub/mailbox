"""Step 2 of Connect in a browser: after Look up the cursor stands in the
password of the first card, ready to type."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

from playwright.sync_api import Page, expect

from benethos_mailbox_service.assembly import Services
from benethos_mailbox_service.config import Settings
from benethos_mailbox_service.data.models import Candidate, Discovery, ProviderType

from ..conftest import browser_admin
from .conftest import apart, served, sign_in


class FoundByMx:
    """Discovery without the network: one server for a password."""

    async def discover(self, caller: Any, email: str) -> Discovery:
        caller.require("discover_account")
        return Discovery(
            email=email,
            domain=email.rpartition("@")[2],
            candidates=[
                Candidate(
                    provider=ProviderType.IMAP,
                    name="Example Mail",
                    credential="password",
                    source="mx",
                    confirmed=True,
                    settings={"host": "imap.example.org", "port": 993},
                )
            ],
        )


def test_the_cursor_stands_in_the_password_after_look_up(
    page: Page, settings: Settings, services: Services
) -> None:
    found = replace(services, discovery=FoundByMx())
    with served(settings, found) as base:
        sign_in(page, base, *apart(browser_admin, found))
        page.goto(f"{base}/ui/accounts/new")
        page.fill('input[name="email"]', "new@example.org")
        page.get_by_role("button", name="Look up").click()
        expect(page.locator("#f-password-1")).to_be_focused()
