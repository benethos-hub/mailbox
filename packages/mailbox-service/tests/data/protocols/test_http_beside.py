"""The client for a service beside this one: HTTPS, or HTTP to this
computer, or HTTP to another host where the settings allow it."""

from __future__ import annotations

import httpx
import pytest

from benethos_mailbox_service.data.protocols.http import (
    BesideClient,
    plain_http_refused,
)
from benethos_mailbox_service.errors import ProviderError, ProviderUnavailableError


@pytest.mark.parametrize(
    ("url", "allow_http", "refused"),
    [
        ("https://hydra.example:4445", False, False),
        ("http://127.0.0.1:4445", False, False),
        ("http://localhost:4445", False, False),
        ("http://[::1]:4445", False, False),
        ("http://hydra:4445", False, True),
        ("http://hydra:4445", True, False),
        ("ftp://hydra:4445", True, True),
        ("http://[", True, True),
    ],
)
def test_plain_http_is_refused_unless_local_or_allowed(
    url: str, allow_http: bool, refused: bool
) -> None:
    assert plain_http_refused(url, allow_http) is refused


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
