"""A server an account names that sends its answer drop by drop: one
request ends all the same, or it would hold up the sync of every account
after its own."""

from __future__ import annotations

from collections.abc import AsyncIterator

import anyio
import httpx
import pytest

from benethos_mailbox_service.data.protocols.http import ServerClient
from benethos_mailbox_service.errors import OutcomeUnknownError


async def test_a_request_ends_though_each_read_is_answered() -> None:
    class Drops(httpx.AsyncByteStream):
        async def __aiter__(self) -> AsyncIterator[bytes]:
            for _ in range(100):
                await anyio.sleep(0.05)
                yield b" "

    client = ServerClient(
        transport=httpx.MockTransport(lambda r: httpx.Response(200, stream=Drops())),
        whole=0.2,
    )
    with anyio.fail_after(2), pytest.raises(OutcomeUnknownError, match="in time"):
        await client.request("GET", "https://jmap.example/")
