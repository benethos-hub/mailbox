"""The door in the way oauth: its 401 names the document of the
protected resource as the SDK's own client reads it (RFC 9728), with
invalid_token where a token was presented (RFC 6750). The other ways
keep their plain challenge."""

from __future__ import annotations

from typing import Any
from urllib.parse import urlsplit

import httpx2
import pytest
from mcp.client.auth.utils import (
    build_protected_resource_metadata_discovery_urls,
    extract_field_from_www_auth,
    extract_resource_metadata_from_www_auth,
)
from mcp.server.auth.routes import build_resource_metadata_url
from mcp.server.transport_security import TransportSecuritySettings
from mcp.shared.auth import ProtectedResourceMetadata
from pydantic import AnyHttpUrl
from starlette.testclient import TestClient

from benethos_mailbox_mcp.callers import Callers, Way, protected
from benethos_mailbox_mcp.serving import door as door_serving
from benethos_mailbox_mcp.serving import guards, server
from benethos_mailbox_mcp.serving import http as http_serving

from ..callers_helpers import ALICE, Service

PUBLIC = "https://mcp.example.org/mcp"
PROTECTED = protected.Protected(PUBLIC, "https://auth.example.org")
METADATA = "https://mcp.example.org/.well-known/oauth-protected-resource/mcp"
UNCHECKED = TransportSecuritySettings(enable_dns_rebinding_protection=False)


def _offer(operations: set[str] | None) -> tuple[str, ...]:
    return ("server_status",)


@pytest.fixture
def oauth_door() -> Callers:
    return Callers(Service().connect, _offer, 60, way=Way(PUBLIC))


async def _answer(
    door: Callers,
    headers: list[tuple[bytes, bytes]],
    protected: protected.Protected | None = PROTECTED,
    path: str = "/mcp",
    method: str = "POST",
    security: TransportSecuritySettings = UNCHECKED,
) -> dict[str, Any]:
    sent: list[dict[str, Any]] = []

    async def send(message: dict[str, Any]) -> None:
        sent.append(message)

    async def receive() -> dict[str, Any]:
        return {"type": "http.request"}

    async def inner(scope: Any, receive: Any, send: Any) -> None:
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b"inner"})

    app = door_serving.caller_door(inner, door, protected, security=security)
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
    root = protected.Protected("https://mcp.example.org/", "https://a.example.org")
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


# --- the document ---------------------------------------------------------------


def test_every_address_the_sdk_tries_is_served() -> None:
    tried = build_protected_resource_metadata_discovery_urls(METADATA, PUBLIC)
    assert {urlsplit(url).path for url in tried} == PROTECTED.paths


@pytest.mark.parametrize("path", sorted(PROTECTED.paths))
async def test_the_document_needs_no_token(oauth_door: Callers, path: str) -> None:
    answer = await _answer(oauth_door, [], path=path, method="GET")
    assert answer["status"] == 200
    found = ProtectedResourceMetadata.model_validate_json(answer["body"])
    assert str(found.resource) == PUBLIC
    assert [str(a) for a in found.authorization_servers] == [
        "https://auth.example.org/"
    ]
    assert found.bearer_methods_supported == ["header"]
    assert found.scopes_supported is None
    assert found.resource_name == protected.RESOURCE_NAME
    headers = answer["headers"]
    assert headers[b"content-type"] == b"application/json"
    assert headers[b"cache-control"] == b"public, max-age=3600"
    assert headers[b"access-control-allow-origin"] == b"*"


async def test_the_document_is_read_from_any_host(oauth_door: Callers) -> None:
    """Ahead of the check of Host and Origin, which refuses the request
    to the server itself."""
    checked = guards.transport_security("0.0.0.0", ["mcp.example.org"], [])
    other = [(b"host", b"rebound.example"), (b"origin", b"https://rebound.example")]
    path = urlsplit(METADATA).path
    answer = await _answer(oauth_door, other, path=path, method="GET", security=checked)
    assert answer["status"] == 200
    answer = await _answer(oauth_door, other, security=checked)
    assert answer["status"] == 421


async def test_a_browser_may_ask_first(oauth_door: Callers) -> None:
    answer = await _answer(
        oauth_door, [], path=urlsplit(METADATA).path, method="OPTIONS"
    )
    assert answer["status"] == 204
    assert answer["headers"][b"access-control-allow-methods"] == b"GET, OPTIONS"


async def test_the_document_is_read_alone(oauth_door: Callers) -> None:
    answer = await _answer(oauth_door, [], path=urlsplit(METADATA).path, method="POST")
    assert answer["status"] == 405
    assert answer["headers"][b"allow"] == b"GET, OPTIONS"


@pytest.mark.parametrize(
    "path", ["/mcp", "/.well-known/oauth-protected-resource/other", "/"]
)
async def test_nothing_else_passes_without_a_token(
    oauth_door: Callers, path: str
) -> None:
    answer = await _answer(oauth_door, [], path=path, method="GET")
    assert answer["status"] == 401
    assert answer["body"] != b"inner"


async def test_the_other_ways_serve_no_document(oauth_door: Callers) -> None:
    answer = await _answer(
        oauth_door, [], protected=None, path=urlsplit(METADATA).path, method="GET"
    )
    assert answer["status"] == 401
    assert answer["headers"][b"www-authenticate"] == b"Bearer"


async def test_an_api_token_is_refused_like_any_unknown_one(
    oauth_door: Callers,
) -> None:
    # The service takes ALICE and names no connection for it.
    headers = [(b"authorization", f"Bearer {ALICE}".encode())]
    answer = await _answer(oauth_door, headers)
    assert answer["status"] == 401
    read = _as_the_sdk_reads(answer)
    assert extract_field_from_www_auth(read, "error") == "invalid_token"
    assert extract_resource_metadata_from_www_auth(read) == METADATA
    assert oauth_door.refused(ALICE)


def test_serve_http_puts_the_door_in_front_in_the_way_oauth(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """On an open bind with the hosts named and no token of its own:
    the app it runs refuses a request without a bearer and names where
    to sign in, and serves the document of the protected resource."""
    ran: list[Any] = []
    monkeypatch.setattr(http_serving, "run_http", lambda app, **_: ran.append(app))
    built = server.build_passthrough(Service().connect, 60, way=Way(PUBLIC))
    http_serving.serve_http(
        built,
        host="0.0.0.0",
        port=8000,
        path="/mcp",
        allowed_hosts=["mcp.example.org"],
        allowed_origins=[],
        log_level="INFO",
        token=None,
        callers=server.callers_of(built),
        protected=PROTECTED,
    )
    [app] = ran
    with TestClient(app, base_url="http://mcp.example.org") as client:
        refused = client.post("/mcp", json={}, headers={"Accept": "application/json"})
        assert refused.status_code == 401
        assert "resource_metadata=" in refused.headers["www-authenticate"]
        document = client.get("/.well-known/oauth-protected-resource/mcp")
        assert document.status_code == 200
