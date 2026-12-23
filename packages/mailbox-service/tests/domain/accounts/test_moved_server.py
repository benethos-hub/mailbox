"""A stored credential goes to no server the settings did not name before,
however the change is written: by host, port and security, as the adapter
connects."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient

from benethos_mailbox_service.assembly import build_services, create_app
from benethos_mailbox_service.config import Settings
from benethos_mailbox_service.data.models import ProviderType
from benethos_mailbox_service.data.protocols.imap import ImapSession
from benethos_mailbox_service.data.protocols.smtp import SmtpSession
from benethos_mailbox_service.data.providers import (
    CredentialReader,
    ProviderSettings,
    Timing,
)
from benethos_mailbox_service.data.providers.imap import ImapProvider
from benethos_mailbox_service.domain.accounts.checks import moved_to

from ...conftest import admin_bearer, set_master_key
from ...imap_fake import FakeMailBox
from ...smtp_fake import FakeSmtpServer

IMAP = ProviderType.IMAP
SETTINGS = {
    "host": "imap.example.org",
    "username": "me@example.org",
    "smtp_host": "smtp.example.org",
}


@pytest.fixture
def world(
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[tuple[TestClient, str, FakeMailBox]]:
    """An IMAP account with its password stored, and its server."""
    set_master_key(monkeypatch)
    box, smtp = FakeMailBox(), FakeSmtpServer()

    def factory(
        kind: ProviderType, settings: ProviderSettings, credentials: CredentialReader
    ) -> ImapProvider:
        return ImapProvider(
            settings,
            credentials,
            session_factory=lambda s: ImapSession(s, client_factory=box),
            smtp_factory=lambda s: SmtpSession(s, connection_factory=smtp),
            timing=Timing(sleep=lambda seconds: None),
        )

    settings = Settings(storage="memory")
    services = build_services(settings, provider_factory=factory)
    services.vault.initialize()
    client = TestClient(create_app(settings, services), headers=admin_bearer(services))
    account = client.post(
        "/v1/accounts",
        json={
            "provider": "imap",
            "email": "me@example.org",
            "settings": SETTINGS,
            "credentials": {"password": "secret"},
        },
    )
    assert account.status_code == 201, account.text
    yield client, f"/v1/accounts/{account.json()['id']}", box


@pytest.mark.parametrize(
    "change",
    [
        {"port": "8443"},
        {"port": 8443},
        {"smtp_port": "2525"},
        {"security": "starttls"},
        {"smtp_security": "starttls"},
        {"port": 993, "security": "starttls"},
    ],
)
def test_another_server_needs_the_password_again(
    world: tuple[TestClient, str, FakeMailBox], change: dict[str, Any]
) -> None:
    client, url, box = world
    box.calls.clear()
    refused = client.patch(url, json={"settings": change})
    assert refused.status_code == 400, refused.text
    assert "name the credential password again" in refused.json()["error"]["message"]
    assert box.calls == []
    credentials = {"password": "secret"}
    named = client.patch(url, json={"settings": change, "credentials": credentials})
    assert named.status_code == 200, named.text


@pytest.mark.parametrize(
    "change", [{"port": 993}, {"port": "993", "security": "tls"}, {"smtp_port": 465}]
)
def test_the_same_server_written_out_needs_nothing(
    world: tuple[TestClient, str, FakeMailBox], change: dict[str, Any]
) -> None:
    client, url, _ = world
    assert client.patch(url, json={"settings": change}).status_code == 200


def test_a_host_that_is_no_text_is_refused(
    world: tuple[TestClient, str, FakeMailBox],
) -> None:
    client, url, box = world
    box.calls.clear()
    changed = client.patch(url, json={"settings": {"host": 134744072}})
    created = client.post(
        "/v1/accounts",
        json={
            "provider": "imap",
            "email": "you@example.org",
            "settings": {**SETTINGS, "smtp_host": 2130706433},
            "credentials": {"password": "secret"},
        },
    )
    for answer, key in ((changed, "host"), (created, "smtp_host")):
        assert answer.status_code == 400
        assert f"settings.{key} must be a host name" in answer.text
    assert box.calls == []


def test_a_server_moves_by_host_port_and_security() -> None:
    before = {"host": "h"}
    assert moved_to(IMAP, before, {"host": "h", "port": "8443"}) == "host"
    assert moved_to(IMAP, before, {"host": "H", "port": 993}) is None
    assert moved_to(ProviderType.POP3, before, {"host": "h", "port": 995}) is None
    assert moved_to(ProviderType.JMAP, before, {"host": "h", "port": 443}) is None
    # A setting stored before it was refused is mended like any other.
    assert moved_to(IMAP, {"host": 134744072}, before) == "host"
    assert moved_to(IMAP, {"host": "h", "port": "x"}, before) == "host"
