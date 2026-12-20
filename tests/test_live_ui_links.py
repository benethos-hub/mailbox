"""The live check of the UI held to the pages it reads: the link to a
message it looks for in a list is taken from a list the service renders,
not written by hand. A list hands itself on to a message's page in
``?list=``, and the live check found no message for eight days after
that came, while every offline test stayed green."""

from __future__ import annotations

import asyncio
import importlib.util
import secrets
import sys
from datetime import UTC, datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient

from benethos_mailbox_service.assembly import build_services, create_app
from benethos_mailbox_service.config import Settings
from benethos_mailbox_service.data.models import Address, Message, ProviderType
from benethos_mailbox_service.data.providers import (
    CredentialReader,
    ProviderSettings,
    Reads,
    build_provider,
)
from benethos_mailbox_service.data.providers.memory import MemoryProvider
from benethos_mailbox_service.data.secrets import PasswordHasher, Scrypt
from benethos_mailbox_service.domain.rights import ADMIN_SERVICE
from benethos_mailbox_service.domain.rights.access import Access

from .repository_helpers import ROOT

LIVE = ROOT / "live"
UI_MAIL = LIVE / "mailbox-service" / "service_common" / "ui_mail.py"
# An id in the form the service gives a message of an IMAP account.
MESSAGE = "msg_" + secrets.token_hex(8)
SUBJECT = "A mail of the guard"


@pytest.fixture(autouse=True)
def _live_common(monkeypatch: pytest.MonkeyPatch) -> None:
    """``live/common`` importable as ``common``, as in the development
    environment, also where the dev group is not installed."""
    monkeypatch.syspath_prepend(str(LIVE))


def _ui_mail() -> Any:
    """``service_common/ui_mail.py`` as a module: its folder is not
    installed."""
    spec = importlib.util.spec_from_file_location("live_ui_mail", UI_MAIL)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def signed_in() -> tuple[TestClient, str]:
    """A service in memory with one account holding one message, and a
    browser signed in to it the way the live check signs in."""
    message = Message(
        id=MESSAGE,
        folder_ids=["inbox"],
        subject=SUBJECT,
        sender=Address(email="alice@example.org"),
        to=[Address(email="me@example.org")],
        date=datetime(2026, 12, 1, tzinfo=UTC),
        text_body="body",
    )

    def factory(
        kind: ProviderType, settings: ProviderSettings, credentials: CredentialReader
    ) -> Reads:
        if kind is ProviderType.MEMORY:
            return MemoryProvider(messages=[message])
        return build_provider(kind, settings, credentials)

    settings = Settings(storage="memory")
    services = build_services(
        settings,
        provider_factory=factory,
        password_hasher=PasswordHasher(Scrypt(log_n=4, r=1, p=1)),
    )
    admin = Access("usr_guard", "guard", [], service=ADMIN_SERVICE)
    account = asyncio.run(
        services.accounts.create(admin, ProviderType.MEMORY, "me@example.org")
    )
    made = asyncio.run(services.users.create_admin("admin"))
    browser = TestClient(create_app(settings, services))
    from common.admin import csrf_of, ui_sign_in

    asked = ui_sign_in(browser, "admin", made.password)
    own = secrets.token_urlsafe(18)
    changed = browser.post(
        "/ui/password",
        data={
            "csrf_token": csrf_of(asked.text),
            "current_password": made.password,
            "new_password": own,
            "repeat_password": own,
        },
    )
    assert "Password changed." in changed.text
    return browser, f"/ui/accounts/{account.id}"


def test_the_live_check_finds_a_message_in_a_list_the_service_renders(
    signed_in: tuple[TestClient, str],
) -> None:
    browser, base = signed_in
    ui_mail = _ui_mail()
    for asked in ({}, {"folder": "inbox", "subject": SUBJECT}):
        page = browser.get(f"{base}/mail", params=asked).text
        # The page hands its list on, which the live check must allow for.
        assert f'href="{base}/mail/{MESSAGE}?list=' in page
        found = ui_mail.message_link(page, base)
        assert found is not None, asked
        assert (found["path"], found["id"]) == (f"{base}/mail/{MESSAGE}", MESSAGE)
        assert browser.get(found["path"]).status_code == 200
