"""What the page's script does on the forms: fields that show only for a
choice."""

from __future__ import annotations

from playwright.sync_api import Page, expect

from benethos_mailbox_service.assembly import Services
from benethos_mailbox_service.config import Settings
from benethos_mailbox_service.data.models import Folder, FolderRole, ProviderType

from ..conftest import browser_admin, create_account, memory_of, relearn
from .conftest import apart, served, sign_in, violations


def test_the_one_time_password_box_shows_with_the_ui_alone(
    page: Page, settings: Settings, services: Services
) -> None:
    with served(settings, services) as base:
        sign_in(page, base, *apart(browser_admin, services))
        page.goto(f"{base}/ui/users/new")
        box = page.locator('input[name="one_time"]')
        expect(box).to_be_hidden()
        page.check('input[name="signs_in_to"][value="ui"]')
        expect(box).to_be_visible()
        expect(box).to_be_enabled()
        page.check('input[name="signs_in_to"][value="api"]')
        expect(box).to_be_hidden()
        expect(box).to_be_disabled()
        assert violations(page) == []


def test_delete_for_good_among_the_actions_asks_first(
    page: Page, settings: Settings, services: Services
) -> None:
    account = apart(
        create_account, services.accounts, ProviderType.MEMORY, "me@example.com"
    )
    memory_of(services, account.id).folders.append(
        Folder(id="trash", name="Trash", role=FolderRole.TRASH)
    )
    apart(relearn, services, account.id)
    with served(settings, services) as base:
        sign_in(page, base, *apart(browser_admin, services))
        page.goto(f"{base}/ui/accounts/{account.id}/mail")
        page.locator('input[name="ids"]').first.check()
        page.select_option("#f-batch-action", "delete")
        page.click('#batch button[type="submit"]')
        dialog = page.locator("dialog#confirm")
        expect(dialog).to_be_visible()
        expect(page.locator("#confirm-ok")).to_have_text("Delete for good")
        page.click("dialog#confirm button[value=cancel]")
        expect(dialog).to_be_hidden()
        page.select_option("#f-batch-action", "read")
        page.click('#batch button[type="submit"]')
        expect(page.get_by_text("1 message marked read.")).to_be_visible()
        assert violations(page) == []
