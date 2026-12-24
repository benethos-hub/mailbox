"""A refused Connect says "Try again": the servers stay folded where the
provider refused the sign-in and open where it could not be reached,
and the other ways to connect follow under the card."""

from __future__ import annotations

import re

import pytest
from fastapi.testclient import TestClient

from benethos_mailbox_service.assembly import Services
from benethos_mailbox_service.data.providers import settings
from benethos_mailbox_service.data.providers.memory import MemoryProvider
from benethos_mailbox_service.errors import (
    MailboxServiceError,
    ProviderAuthError,
    ProviderUnavailableError,
)

from ...ui_helpers import post


def _refused(
    ui: TestClient,
    services: Services,
    monkeypatch: pytest.MonkeyPatch,
    error: MailboxServiceError,
) -> str:
    services.vault.initialize()

    async def refuse(self: MemoryProvider) -> None:
        raise error

    monkeypatch.setattr(MemoryProvider, "verify", refuse)
    return post(
        ui,
        "/ui/accounts",
        {
            "email": "c@example.org",
            "provider": "memory",
            "host": "imap.example.org",
            "password": "typed",
        },
    ).text


def _servers(page: str) -> str:
    fold = re.search(r'<details class="fold"[^>]*>\s*<summary>Servers</summary>', page)
    assert fold, "the servers stand in a fold"
    return fold[0]


@pytest.mark.usefixtures("master_key")
def test_a_refused_sign_in_tries_again_with_the_servers_folded(
    ui: TestClient, services: Services, monkeypatch: pytest.MonkeyPatch
) -> None:
    page = _refused(ui, services, monkeypatch, ProviderAuthError("login failed"))
    assert "<h2>2. Try again</h2>" in page and "Your servers" not in page
    assert " open" not in _servers(page)
    assert "login failed" in page
    # The other ways come from a new lookup of the same address.
    ways = page.split('action="/ui/accounts/discover"')[2]
    assert 'name="email" value="c@example.org"' in ways
    assert "Other ways to connect" in ways


@pytest.mark.usefixtures("master_key")
def test_a_server_not_reached_tries_again_with_the_servers_open(
    ui: TestClient, services: Services, monkeypatch: pytest.MonkeyPatch
) -> None:
    page = _refused(
        ui, services, monkeypatch, ProviderUnavailableError("no answer from the host")
    )
    assert "<h2>2. Try again</h2>" in page
    assert " open" in _servers(page)


def _marked(page: str) -> list[str]:
    """The ids of the fields a page marks as wrong."""
    return re.findall(r'<(?:input|select) id="([^"]+)"[^>]*aria-invalid="true"', page)


@pytest.mark.usefixtures("master_key")
def test_a_refused_password_is_marked(
    ui: TestClient, services: Services, monkeypatch: pytest.MonkeyPatch
) -> None:
    page = _refused(ui, services, monkeypatch, ProviderAuthError("login failed"))
    assert _marked(page) == ["f-password"]
    assert "Why it failed stands under the password." in page


@pytest.mark.usefixtures("master_key")
def test_another_failure_marks_no_field(
    ui: TestClient, services: Services, monkeypatch: pytest.MonkeyPatch
) -> None:
    page = _refused(ui, services, monkeypatch, ProviderUnavailableError("no answer"))
    assert _marked(page) == [] and "stands under" not in page
    assert '<div class="notice err" role="alert">No answer.</div>' in page


@pytest.mark.usefixtures("master_key")
@pytest.mark.parametrize("port", ["99999", "abc", "0"])
@pytest.mark.parametrize("key", ["port", "smtp_port"])
def test_a_port_that_cannot_be_is_marked_at_its_field(
    ui: TestClient, services: Services, port: str, key: str
) -> None:
    services.vault.initialize()
    fields = {
        "email": "c@example.org",
        "provider": "imap",
        "host": "imap.example.org",
        "username": "c",
        "smtp_host": "smtp.example.org",
        "password": "typed",
        key: port,
    }
    page = post(ui, "/ui/accounts", fields)
    assert page.status_code == 400
    assert _marked(page.text) == [f"f-{key}"]
    assert "The port is a number from 1 to 65535." in page.text
    assert "settings." not in page.text and " open" in _servers(page.text)
    form = page.text.split('action="/ui/accounts"', 1)[1].split("</form>", 1)[0]
    assert form.count("autofocus") == 1


def test_a_port_that_cannot_be_is_marked_on_the_page_of_an_account(
    ui: TestClient,
    services: Services,
    account_id: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def refuse(*args: object, **fields: object) -> None:
        settings.smtp_server({"smtp_host": "smtp.example.org", "smtp_port": 99999}, "c")

    monkeypatch.setattr(services.accounts, "update", refuse)
    page = post(ui, f"/ui/accounts/{account_id}", {"smtp_port": "99999"})
    assert page.status_code == 400 and _marked(page.text) == ["f-smtp_port"]
    assert "The port is a number from 1 to 65535." in page.text
