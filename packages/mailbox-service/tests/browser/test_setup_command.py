"""The command for the first user on the sign-in page copies in a
browser: the script runs on the bare page without an error, and a click
copies the command, or selects it where the clipboard is refused."""

from __future__ import annotations

from playwright.sync_api import Page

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
