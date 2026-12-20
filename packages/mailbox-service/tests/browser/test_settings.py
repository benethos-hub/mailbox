"""The settings page in a browser: its groups fold, a search by the
keyboard, a host of connected apps added and removed, a number set and
the level of the log chosen through the dialogs that ask for the
password once more."""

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
        expect(page.locator("details#group-connect ul.lines").first).to_contain_text(
            "app.example.org"
        )
        remove = page.get_by_role("button", name="Remove app.example.org")
        target = remove.get_attribute("data-dialog")
        remove.click()
        removed = page.locator(f"dialog#{target}")
        expect(removed).to_be_visible()
        page.fill(f"#f-{target}-password", password)
        removed.locator('button[type="submit"]').click()
        expect(page.get_by_text("Entry removed.")).to_be_visible()
        expect(
            page.locator("details#group-connect ul.lines").first
        ).not_to_contain_text("app.example.org")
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
        expect(retention.get_by_text("Days an audit record is kept")).to_be_visible()
        expect(page.locator("details.card")).to_have_count(1)
        assert violations(page) == []


def _set(page: Page, name: str, number: str, password: str) -> None:
    """``name`` set to ``number`` through its dialog."""
    page.click(f'button[data-dialog="set-{name}"]')
    dialog = page.locator(f"dialog#set-{name}")
    expect(dialog).to_be_visible()
    page.fill(f"#f-set-{name}-entry", number)
    page.fill(f"#f-set-{name}-password", password)
    dialog.locator('button[type="submit"]').click()
    expect(page.get_by_text("Setting changed.")).to_be_visible()


def test_a_number_and_a_limit_of_0_set_with_the_password(
    page: Page, settings: Settings, services: Services
) -> None:
    name, password = apart(browser_admin, services)
    live = services.settings.live
    with served(settings, services) as base:
        sign_in(page, base, name, password)
        page.goto(f"{base}/ui/settings?open=requests")
        expect(page.locator("dialog#set-rate_limit_per_minute")).to_contain_text(
            "0 switches the limit off."
        )
        _set(page, "rate_limit_per_minute", "0", password)
        assert live.current().rate_limit_per_minute == 0
        expect(page.locator("details#group-requests")).to_have_attribute("open", "")
        page.goto(f"{base}/ui/settings?open=sign_in")
        _set(page, "session_idle_hours", "0.5", password)
        assert live.current().session_idle_hours == 0.5
        group = page.locator("details#group-sign_in")
        expect(group).to_contain_text("changed here")
        page.goto(f"{base}/ui/settings?open=sync")
        expect(page.locator("dialog#set-sync_interval")).to_contain_text(
            "0 switches the syncing off"
        )
        _set(page, "sync_interval", "0", password)
        assert live.current().sync_interval == 0
        assert violations(page) == []


def test_the_log_level_chosen_in_its_dialog(
    page: Page, settings: Settings, services: Services
) -> None:
    name, password = apart(browser_admin, services)
    live = services.settings.live
    with served(settings, services) as base:
        sign_in(page, base, name, password)
        page.goto(f"{base}/ui/settings?open=installation")
        page.click('button[data-dialog="choose-log_level"]')
        dialog = page.locator("dialog#choose-log_level")
        expect(dialog).to_be_visible()
        expect(dialog).to_contain_text("It applies at once")
        page.select_option("#f-choose-log_level-entry", "debug")
        page.fill("#f-choose-log_level-password", password)
        dialog.locator('button[type="submit"]').click()
        expect(page.get_by_text("Setting changed.")).to_be_visible()
        assert live.current().log_level == "debug"
        assert violations(page) == []
