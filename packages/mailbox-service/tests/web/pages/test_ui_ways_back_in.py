"""The sign-in pages name a way back in: who helps without the password
or without any way of the second factor, and before the first user the
command that makes it, in a code element with a copy button."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from benethos_mailbox_service.assembly import Services

from ...conftest import browser_user
from ...ui_helpers import try_sign_in
from .factor_page_helpers import with_factor


def test_the_sign_in_page_names_who_helps_without_the_password(
    app_client: TestClient,
) -> None:
    page = app_client.get("/ui/login").text
    assert "Forgot the password? An administrator can make a one-time password." in (
        page
    )
    # The script is not loaded where nothing needs it.
    assert "app.js" not in page


def test_the_command_for_the_first_user_can_be_copied(
    app_client: TestClient,
) -> None:
    page = app_client.get("/ui/login?notice=setup").text
    assert (
        '<code class="secret" id="setup-command">'
        "benethos-mailbox-service users create-admin</code>"
    ) in page
    assert 'data-copy="setup-command"' in page
    assert '<script src="/ui/static/js/app.js" defer></script>' in page
    # No command in backticks as plain text any more.
    assert "`benethos-mailbox-service" not in page


@pytest.mark.usefixtures("master_key")
def test_the_code_page_names_who_helps_without_any_way(
    app_client: TestClient, services: Services
) -> None:
    services.vault.initialize()
    name, password = browser_user(services)
    with_factor(services, name)
    try_sign_in(app_client, name, password)
    page = app_client.get("/ui/login/code").text
    assert "None of them left? An administrator can remove your second factor." in (
        page
    )
