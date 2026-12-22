"""A refused Connect says "Try again": the servers stay folded where the
provider refused the sign-in and open where it could not be reached,
and the other ways to connect follow under the card."""

from __future__ import annotations

import re

import pytest
from fastapi.testclient import TestClient

from benethos_mailbox_service.assembly import Services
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
