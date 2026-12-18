"""The door in the way oauth: its 401 names the document of the
protected resource as the SDK's own client reads it (RFC 9728), with
invalid_token where a token was presented (RFC 6750). The other ways
keep their plain challenge."""

from __future__ import annotations

from typing import Any

import httpx2
import pytest
from mcp.client.auth.utils import (
    build_protected_resource_metadata_discovery_urls,
    extract_field_from_www_auth,
    extract_resource_metadata_from_www_auth,
)
from mcp.server.auth.routes import build_resource_metadata_url
from pydantic import AnyHttpUrl

from benethos_mailbox_mcp import transport
from benethos_mailbox_mcp.callers import Callers

from .callers_helpers import ALICE, Service

PUBLIC = "https://mcp.example.org/mcp"
PROTECTED = transport.Protected(PUBLIC, "https://auth.example.org")
METADATA = "https://mcp.example.org/.well-known/oauth-protected-resource/mcp"


def _offer(operations: set[str] | None) -> tuple[str, ...]:
    return ("server_status",)


@pytest.fixture
def oauth_door() -> Callers:
    return Callers(Service().connect, _offer, 60)


async def _answer(
    door: Callers,
    headers: list[tuple[bytes, bytes]],
    protected: transport.Protected | None = PROTECTED,
    path: str = "/mcp",
    method: str = "POST",
) -> dict[str, Any]:
    sent: list[dict[str, Any]] = []

    async def send(message: dict[str, Any]) -> None:
        sent.append(message)

    async def receive() -> dict[str, Any]:
        return {"type": "http.request"}

    async def inner(scope: Any, receive: Any, send: Any) -> None:
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b"inner"})

    app = transport.caller_door(inner, door, protected)
    scope = {"type": "http", "headers": headers, "path": path, "method": method}
    await app(scope, receive, send)
    start = next(m for m in sent if m["type"] == "http.response.start")
    return {
        "status": start["status"],
        "headers": dict(start["headers"]),
        "body": b"".join(m.get("body", b"") for m in sent),
    }


def _as_the_sdk_reads(answer: dict[str, Any]) -> httpx2.Response:
    headers = {k.decode(): v.decode() for k, v in answer["headers"].items()}
    return httpx2.Response(answer["status"], headers=headers)


def test_the_address_of_the_document_is_the_sdks() -> None:
    assert PROTECTED.metadata_url == METADATA
    assert str(build_resource_metadata_url(AnyHttpUrl(PUBLIC))) == METADATA
    root = transport.Protected("https://mcp.example.org/", "https://a.example.org")
    assert root.metadata_url == str(
        build_resource_metadata_url(AnyHttpUrl("https://mcp.example.org/"))
    )


async def test_without_a_token_the_401_names_the_document(oauth_door: Callers) -> None:
    answer = await _answer(oauth_door, [])
    assert answer["status"] == 401
    read = _as_the_sdk_reads(answer)
    assert extract_resource_metadata_from_www_auth(read) == METADATA
    assert extract_field_from_www_auth(read, "error") is None
    urls = build_protected_resource_metadata_discovery_urls(
        extract_resource_metadata_from_www_auth(read), PUBLIC
    )
    assert urls[0] == METADATA


@pytest.mark.parametrize(
    "authorization",
    [
        b"Bearer unknown",  # pragma: allowlist secret
        b"Basic abc",
        b"Bearer ",
    ],
)
async def test_a_token_presented_is_named_invalid(
    oauth_door: Callers, authorization: bytes
) -> None:
    answer = await _answer(oauth_door, [(b"authorization", authorization)])
    assert answer["status"] == 401
    read = _as_the_sdk_reads(answer)
    assert extract_field_from_www_auth(read, "error") == "invalid_token"
    assert extract_resource_metadata_from_www_auth(read) == METADATA


async def test_the_other_ways_keep_the_plain_challenge(oauth_door: Callers) -> None:
    answer = await _answer(oauth_door, [(b"authorization", b"Bearer x")], None)
    assert answer["headers"][b"www-authenticate"] == b"Bearer"
    assert ALICE not in answer["body"].decode()
