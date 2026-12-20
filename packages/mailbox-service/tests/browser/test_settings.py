"""The settings page in a browser: its groups fold, a search by the
keyboard, and a host of connected apps added and removed through the
dialogs that ask for the password once more."""

from __future__ import annotations

from playwright.sync_api import Page, expect

from benethos_mailbox_service.assembly import Services
from benethos_mailbox_service.config import Settings

from ..conftest import browser_admin
from .conftest import apart, served, sign_in, violations

HOSTS = "connect_redirect_hosts"


def test_a_host_added_and_removed_with_the_password(
    page: Page, settings: Settings, services: Services
) -> None:
    name, password = apart(browser_admin, services)
    with served(settings, services) as base:
        sign_in(page, base, name, password)
        page.goto(f"{base}/ui/settings")
        group = page.locator("details#group-connect")
        expect(group).not_to_have_attribute("open", "")
        page.locator("details#group-connect > summary").click()
        expect(group).to_have_attribute("open", "")
        page.click(f'button[data-dialog="add-{HOSTS}"]')
        added = page.locator(f"dialog#add-{HOSTS}")
        expect(added).to_be_visible()
        page.fill(f"#f-add-{HOSTS}-entry", "app.example.org")
        page.fill(f"#f-add-{HOSTS}-password", password)
        added.locator('button[type="submit"]').click()
        expect(page.get_by_text("Entry added.")).to_be_visible()
        # Back with its group open.
        expect(group).to_have_attribute("open", "")
        expect(page.locator("ul.lines").first).to_contain_text("app.example.org")
        remove = page.get_by_role("button", name="Remove app.example.org")
        target = remove.get_attribute("data-dialog")
        remove.click()
        removed = page.locator(f"dialog#{target}")
        expect(removed).to_be_visible()
        page.fill(f"#f-{target}-password", password)
        removed.locator('button[type="submit"]').click()
        expect(page.get_by_text("Entry removed.")).to_be_visible()
        expect(page.locator("ul.lines").first).not_to_contain_text("app.example.org")
        assert violations(page) == []


def test_the_groups_fold_and_a_search_by_the_keyboard(
    page: Page, settings: Settings, services: Services
) -> None:
    with served(settings, services) as base:
        sign_in(page, base, *apart(browser_admin, services))
        page.goto(f"{base}/ui/settings")
        retention = page.locator("details#group-retention")
        summary = page.locator("details#group-retention > summary")
        summary.focus()
        page.keyboard.press("Enter")
        expect(retention).to_have_attribute("open", "")
        page.keyboard.press("Enter")
        expect(retention).not_to_have_attribute("open", "")
        page.fill('input[name="q"]', "audit record")
        page.keyboard.press("Enter")
        page.wait_for_url("**/ui/settings?q=audit+record")
        expect(retention).to_have_attribute("open", "")
        expect(page.get_by_text("Days an audit record is kept")).to_be_visible()
        expect(page.locator("details.card")).to_have_count(1)
        assert violations(page) == []
