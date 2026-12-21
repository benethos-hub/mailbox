"""A list edited in the page and saved once, in a browser: Add and
Remove act in the page and send nothing, the password and the Save show
only while the list differs from the one the service holds, and one
Save takes several changes at once."""

from __future__ import annotations

from playwright.sync_api import Page, expect

from benethos_mailbox_service.assembly import Services
from benethos_mailbox_service.config import Settings

from ..conftest import browser_user
from .conftest import apart, served, sign_in, violations

SHARED = "https://files.example.org/shared/"
LOCAL = "http://127.0.0.1:8080/v1/links/"


def test_the_own_addresses_change_in_the_page_and_save_once(
    page: Page, settings: Settings, services: Services
) -> None:
    name, password = apart(lambda: browser_user(services, service=["attach.own"]))
    user = services.auth.user_named(name)
    assert user is not None
    services.repositories.users.save(user.model_copy(update={"attach_urls": [SHARED]}))
    with served(settings, services) as base:
        sign_in(page, base, name, password)
        page.goto(f"{base}/ui/attach-urls")
        asked = page.locator("#f-urls-password")
        # As it was, the list asks nothing.
        expect(asked).to_be_hidden()
        page.fill("#f-urls-new", LOCAL)
        page.press("#f-urls-new", "Enter")
        expect(page.locator("#f-urls-new")).to_have_value("")
        expect(page.get_by_role("button", name=f"Remove {LOCAL}")).to_be_visible()
        expect(asked).to_be_visible()
        page.get_by_role("button", name=f"Remove {SHARED}").click()
        expect(page.get_by_role("button", name=f"Remove {SHARED}")).to_have_count(0)
        # Nothing reached the service before the Save.
        held = services.repositories.users.get(user.id).attach_urls
        assert held == [SHARED]
        page.fill("#f-urls-password", password)
        page.get_by_role("button", name="Save").click()
        expect(page.get_by_text("Saved. 1 kept.")).to_be_visible()
        assert services.repositories.users.get(user.id).attach_urls == [LOCAL]
        expect(asked).to_be_hidden()
        # Taken out and added again is the list as it was: nothing asked.
        page.get_by_role("button", name=f"Remove {LOCAL}").click()
        expect(asked).to_be_visible()
        page.fill("#f-urls-new", LOCAL)
        page.get_by_role("button", name="Add").click()
        expect(asked).to_be_hidden()
        # A list of two as the page shows it asks nothing either.
        page.fill("#f-urls-new", SHARED)
        page.press("#f-urls-new", "Enter")
        page.fill("#f-urls-password", password)
        page.get_by_role("button", name="Save").click()
        expect(page.get_by_text("Saved. 2 kept.")).to_be_visible()
        expect(asked).to_be_hidden()
        assert violations(page) == []
