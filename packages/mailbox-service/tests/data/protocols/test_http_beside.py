"""The client for a service beside this one: HTTPS, or HTTP to this
computer, or HTTP to another host where the settings allow it."""

from __future__ import annotations

import httpx
import pytest

from benethos_mailbox_service.data.protocols.http import Answer, BesideClient
from benethos_mailbox_service.errors import (
    OutcomeUnknownError,
    ProviderError,
    ProviderUnavailableError,
)


async def test_a_request_to_another_host_over_http_is_not_sent() -> None:
    asked: list[httpx.Request] = []

    def answer(request: httpx.Request) -> httpx.Response:
        asked.append(request)
        return httpx.Response(200)

    client = BesideClient(transport=httpx.MockTransport(answer))
    with pytest.raises(ProviderError):
        await client.request("GET", "http://hydra:4445/health/ready")
    assert asked == []
    allowed = BesideClient(allow_http=True, transport=httpx.MockTransport(answer))
    assert (await allowed.request("GET", "http://hydra:4445/health/ready")).ok
    await client.close()
    await allowed.close()


async def test_a_form_and_a_query_are_sent_and_any_answer_comes_back() -> None:
    seen: list[httpx.Request] = []

    def answer(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(418, json={"x": 1}, headers={"retry-after": "3"})

    client = BesideClient(transport=httpx.MockTransport(answer))
    got = await client.request(
        "POST", "http://127.0.0.1/a", params={"q": "1"}, form={"token": "t"}
    )
    assert (got.status, got.json(), got.retry_after) == (418, {"x": 1}, 3.0)
    assert seen[0].url.query == b"q=1" and seen[0].content == b"token=t"


async def test_no_redirect_is_followed() -> None:
    client = BesideClient(
        transport=httpx.MockTransport(
            lambda r: httpx.Response(302, headers={"location": "https://elsewhere/"})
        )
    )
    assert (await client.request("GET", "https://hydra.example/")).status == 302


async def test_a_large_answer_is_refused() -> None:
    client = BesideClient(
        transport=httpx.MockTransport(lambda r: httpx.Response(200, content=b"x" * 11)),
        max_bytes=10,
    )
    with pytest.raises(ProviderError):
        await client.request("GET", "https://hydra.example/")


async def test_a_host_away_is_unavailable() -> None:
    def refuse(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    client = BesideClient(transport=httpx.MockTransport(refuse))
    with pytest.raises(ProviderUnavailableError):
        await client.request("GET", "https://hydra.example/")


@pytest.mark.parametrize(
    ("value", "seconds"), [("12", 12), ("\u00b2", 0), ("9" * 400, 0), ("soon", 0)]
)
def test_the_wait_a_server_asks_for(value: str, seconds: float) -> None:
    assert Answer(503, b"", {"retry-after": value}).retry_after == seconds


async def test_a_redirect_to_no_address_is_an_answer_nobody_can_read() -> None:
    """httpx reads the address of a redirect also where it follows none."""

    def away(request: httpx.Request) -> httpx.Response:
        return httpx.Response(302, headers={"location": "mailto:x"})

    client = BesideClient(transport=httpx.MockTransport(away))
    with pytest.raises(OutcomeUnknownError):
        await client.request("GET", "https://hydra.example/")
