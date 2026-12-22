"""A list edited in the page and saved once, in a browser: Add and
Remove act in the page and send nothing, Save shows only while the list
differs from the one the service holds and opens a dialog that lists
each change and asks the password once, and one Save takes several
changes at once."""

from __future__ import annotations

from playwright.sync_api import Page, expect

from benethos_mailbox_service.assembly import Services
from benethos_mailbox_service.config import Settings

from ..conftest import browser_user
from .conftest import apart, served, sign_in, violations

SHARED = "https://files.example.org/shared/"
LOCAL = "http://127.0.0.1:8080/v1/links/"


def test_after_cancel_save_asks_again_with_what_was_added(
    page: Page, settings: Settings, services: Services
) -> None:
    """The dialog that came back stays in the form, closed, and with it a
    password field that must be filled: it does not hold up the Save."""
    name, password = apart(lambda: browser_user(services, service=["attach.own"]))
    user = services.auth.user_named(name)
    assert user is not None
    with served(settings, services) as base:
        sign_in(page, base, name, password)
        page.goto(f"{base}/ui/users/{user.id}?tab=settings")
        save = page.locator('button[name="step"][value="review"]')
        dialog = page.locator("dialog#save-urls")
        page.fill("#f-urls-new", LOCAL)
        save.click()
        expect(dialog).to_contain_text(f"Adds {LOCAL}")
        dialog.get_by_role("button", name="Cancel").click()
        expect(dialog).to_be_hidden()
        page.fill("#f-urls-new", SHARED)
        save.click()
        expect(dialog).to_contain_text("Save 2 changes?")
        page.fill("#f-save-urls-password", password)
        dialog.get_by_role("button", name="Save").click()
        expect(page.get_by_text("Saved. 2 kept.")).to_be_visible()


def test_the_own_addresses_change_in_the_page_and_save_once(
    page: Page, settings: Settings, services: Services
) -> None:
    name, password = apart(lambda: browser_user(services, service=["attach.own"]))
    user = services.auth.user_named(name)
    assert user is not None
    services.repositories.users.save(user.model_copy(update={"attach_urls": [SHARED]}))
    with served(settings, services) as base:
        sign_in(page, base, name, password)
        page.goto(f"{base}/ui/users/{user.id}?tab=settings")
        save = page.locator('button[name="step"][value="review"]')
        # As it was, the list asks nothing.
        expect(save).to_be_hidden()
        page.fill("#f-urls-new", LOCAL)
        page.press("#f-urls-new", "Enter")
        expect(page.locator("#f-urls-new")).to_have_value("")
        expect(page.get_by_role("button", name=f"Remove {LOCAL}")).to_be_visible()
        expect(save).to_be_visible()
        page.get_by_role("button", name=f"Remove {SHARED}").click()
        expect(page.get_by_role("button", name=f"Remove {SHARED}")).to_have_count(0)
        # Nothing reached the service before the Save, nor with it.
        save.click()
        dialog = page.locator("dialog#save-urls")
        expect(dialog).to_be_visible()
        expect(dialog).to_contain_text("Save 2 changes?")
        expect(dialog).to_contain_text(f"Adds {LOCAL}")
        expect(dialog).to_contain_text(f"Takes out {SHARED}")
        expect(dialog).to_contain_text("Your password confirms it is you.")
        expect(page.locator("#f-save-urls-password")).to_be_focused()
        assert services.repositories.users.get(user.id).attach_urls == [SHARED]
        page.fill("#f-save-urls-password", password)
        dialog.get_by_role("button", name="Save").click()
        expect(page.get_by_text("Saved. 1 kept.")).to_be_visible()
        assert services.repositories.users.get(user.id).attach_urls == [LOCAL]
        expect(save).to_be_hidden()
        # Taken out and added again is the list as it was: nothing asked.
        page.get_by_role("button", name=f"Remove {LOCAL}").click()
        expect(save).to_be_visible()
        page.fill("#f-urls-new", LOCAL)
        page.get_by_role("button", name="Add").click()
        expect(save).to_be_hidden()
        # A list of two as the page shows it, saved with Enter in the
        # dialog's password.
        page.fill("#f-urls-new", SHARED)
        page.press("#f-urls-new", "Enter")
        save.click()
        page.fill("#f-save-urls-password", password)
        page.press("#f-save-urls-password", "Enter")
        expect(page.get_by_text("Saved. 2 kept.")).to_be_visible()
        expect(save).to_be_hidden()
        assert violations(page) == []
