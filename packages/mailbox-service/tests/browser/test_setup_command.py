"""The command for the first user on the sign-in page copies in a
browser: the script runs on the bare page without an error, and a click
copies the command, or selects it where the clipboard is refused."""

from __future__ import annotations

import re

from playwright.sync_api import Page, expect

from benethos_mailbox_service.assembly import Services
from benethos_mailbox_service.config import Settings

from .conftest import served

COMMAND = "benethos-mailbox-service users create-admin"
# What the click did: the icon of a copy, or the text selected.
DONE = """() => {
    const use = document.querySelector('[data-copy="setup-command"] use');
    return [use.getAttribute("href"), String(window.getSelection())];
}"""


def test_the_command_for_the_first_user_copies(
    page: Page, settings: Settings, services: Services
) -> None:
    errors: list[str] = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    with served(settings, services) as base:
        page.goto(f"{base}/ui/login?notice=setup")
        assert page.inner_text("#setup-command") == COMMAND
        page.click('[data-copy="setup-command"]')
        page.wait_for_function(
            """() => document.querySelector('[data-copy="setup-command"] use')
                .getAttribute("href").endsWith("#clipboard-check")
              || String(window.getSelection()).trim().length > 0"""
        )
        icon, selected = page.evaluate(DONE)
        assert icon.endswith("#clipboard-check") or selected.strip() == COMMAND
    assert not errors, errors


def test_two_copies_in_a_row_leave_the_icon_as_it_was(
    page: Page, settings: Settings, services: Services
) -> None:
    """The check mark of the first is no icon to come back to."""
    page.add_init_script(
        """Object.defineProperty(navigator, "clipboard", {
            value: { writeText: () => Promise.resolve() } })"""
    )
    with served(settings, services) as base:
        page.goto(f"{base}/ui/login?notice=setup")
        button = page.locator('[data-copy="setup-command"]')
        icon = button.locator("use")
        button.click()
        expect(icon).to_have_attribute("href", re.compile("#clipboard-check$"))
        page.wait_for_timeout(500)
        button.click()
        # Once both have ended, and not in between.
        page.wait_for_timeout(2500)
        expect(icon).to_have_attribute("href", re.compile("#clipboard$"))
