"""What the page's script does on the forms: fields that show only for a
choice."""

from __future__ import annotations

from playwright.sync_api import Page, expect

from benethos_mailbox_service.assembly import Services
from benethos_mailbox_service.config import Settings

from ..conftest import browser_admin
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
