"""A credential a JMAP server refused: it is not sent again until the
account is verified, as for every other kind of account."""

from __future__ import annotations

from collections.abc import Awaitable, Callable

import httpx
import pytest

from benethos_mailbox_service.errors import ProviderAuthError

from ...jmap_fake import FakeJmap
from .jmap_adapter import adapter


async def test_a_refused_credential_is_not_sent_again() -> None:
    """Whoever asks. A person who verifies tries it once more."""
    server = FakeJmap()
    jmap = adapter(server)
    refused = httpx.Response(401)

    async def fails(ask: Callable[[], Awaitable[object]]) -> None:
        with pytest.raises(ProviderAuthError):
            await ask()

    server.next_answer = refused
    await fails(jmap.list_folders)
    for ask in (jmap.list_folders, lambda: jmap.wait_for_change(1)):
        await fails(ask)
    assert len(server.requests) == 1
    server.next_answer = refused
    await fails(jmap.verify)
    await fails(jmap.list_folders)
    assert len(server.requests) == 2
    await jmap.verify()
    assert await jmap.list_folders()


async def test_an_event_source_that_refuses_the_credential_ends_it() -> None:
    server = FakeJmap()
    jmap = adapter(server)
    await jmap.list_folders()
    client = jmap._account.client
    with pytest.raises(ProviderAuthError):
        server.next_answer = httpx.Response(401)
        async with client.events("Email", 60, 1):
            pass
    asked = len(server.requests)
    with pytest.raises(ProviderAuthError):
        await jmap.list_folders()
    assert len(server.requests) == asked
