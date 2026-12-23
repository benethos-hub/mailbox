"""An answer that is none. One that comes drop by drop ends all the same, or
it would hold up the sync of every account after its own, and one that does
not decode says that the request was done."""

from __future__ import annotations

from collections.abc import AsyncIterator

import anyio
import httpx
import pytest

from benethos_mailbox_service.data.protocols.http import (
    ApiClient,
    BesideClient,
    ServerClient,
)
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


@pytest.mark.parametrize("make", [ApiClient, ServerClient, BesideClient])
async def test_an_answer_that_does_not_decode_leaves_the_outcome_open(
    make: type[ApiClient] | type[ServerClient] | type[BesideClient],
) -> None:
    """The request was done: a send that is tried again goes out twice."""

    def broken(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            headers={"content-encoding": "gzip"},
            stream=httpx.ByteStream(b"no gzip at all"),
        )

    client = make(transport=httpx.MockTransport(broken))
    with pytest.raises(OutcomeUnknownError, match="DecodingError"):
        await client.request("POST", "https://mail.example.org/send")
    await client.close()
