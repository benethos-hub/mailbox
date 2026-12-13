"""How large an answer of a provider's API may be, with each provider
built as the registry builds it."""

from __future__ import annotations

import base64
from email.message import EmailMessage
from typing import Any

import httpx
import pytest

from benethos_mailbox_service.common import mail_sizes
from benethos_mailbox_service.data.protocols.http import api
from benethos_mailbox_service.data.providers.gmail import GmailProvider
from benethos_mailbox_service.data.providers.gmail.reading import source
from benethos_mailbox_service.data.providers.gmail.shapes import GmailMessage
from benethos_mailbox_service.data.providers.microsoft import MicrosoftProvider
from benethos_mailbox_service.errors import ProviderError

from ...gmail_fake import TOKEN, FakeGmail
from ...oauth_fake import Tokens


def _answering(monkeypatch: pytest.MonkeyPatch, handler: Any) -> None:
    """Every client the service makes from now on talks to ``handler``."""

    def client(transport: Any, timeout: float) -> httpx.AsyncClient:
        return httpx.AsyncClient(transport=httpx.MockTransport(handler))

    monkeypatch.setattr(api, "new_client", client)


async def test_gmail_reads_a_mail_with_the_largest_attachments(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Gmail answers the source in base64 inside JSON, a third larger
    than the source itself."""
    mail = EmailMessage()
    mail["Subject"] = "Large"
    mail.set_content("See the file.")
    payload = bytes(range(256)) * (24 * 1024 * 4)
    mail.add_attachment(
        payload, maintype="application", subtype="octet-stream", filename="a.bin"
    )
    raw = mail.as_bytes()
    gmail = FakeGmail()
    message_id = gmail.add_message(raw=raw)
    _answering(monkeypatch, gmail)
    assert await GmailProvider(Tokens(TOKEN)).get_raw(message_id) == raw


def test_a_gmail_source_is_held_to_the_size_of_a_whole_message() -> None:
    raw = b"x" * (mail_sizes.MESSAGE_BYTES + 1)
    message = GmailMessage(id="m", raw=base64.urlsafe_b64encode(raw).decode())
    with pytest.raises(ProviderError, match="larger than"):
        source(message)


async def test_microsoft_answers_are_held_to_the_size_of_a_whole_message(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    large = b"x" * (mail_sizes.MESSAGE_BYTES + 1)
    _answering(monkeypatch, lambda request: httpx.Response(200, content=large))
    with pytest.raises(ProviderError, match="larger than"):
        await MicrosoftProvider(Tokens(TOKEN)).get_raw("m")
