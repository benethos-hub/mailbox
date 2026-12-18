"""Sessions in the way oauth: the token an app gets on renewal goes on
in the session the last one opened, another app of the same user does
not, and the notice of a changed tool list reaches every stream of that
user and app."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

import anyio
import pytest
from mcp.client import Client
from mcp.client.streamable_http import create_mcp_http_client, streamable_http_client
from starlette.testclient import TestClient

from benethos_mailbox_mcp import server, transport
from benethos_mailbox_mcp.callers import Callers, Way

from .callers_helpers import SHARE, Service, names
from .http_helpers import serving
from .rights_helpers import LIST_CHANGED, ME, me_with

PUBLIC = "http://127.0.0.1/mcp"
FIRST = "first-token-of-the-reader"  # pragma: allowlist secret
RENEWED = "renewed-token-of-the-reader"  # pragma: allowlist secret
WRITER = "token-of-the-writer"  # pragma: allowlist secret
STRANGER = "token-of-another-user"  # pragma: allowlist secret
INITIALIZE = {
    "jsonrpc": "2.0",
    "id": 1,
    "method": "initialize",
    "params": {
        "protocolVersion": "2025-06-18",
        "capabilities": {},
        "clientInfo": {"name": "test", "version": "1"},
    },
}
PING = {"jsonrpc": "2.0", "id": 2, "method": "ping"}
MCP_HEADERS = {"Accept": "application/json, text/event-stream"}


def _of(user: str, app: str, me: dict[str, Any] = ME) -> tuple[int, dict[str, Any]]:
    connection = {"app_id": app, "app_name": app, "resources": [PUBLIC]}
    return 200, {**me, "user_id": user, "connection": connection}


@pytest.fixture
def two_apps() -> Service:
    found = Service()
    found.answers[FIRST] = _of("usr_alice", "app-reader")
    found.answers[RENEWED] = _of("usr_alice", "app-reader")
    found.answers[WRITER] = _of("usr_alice", "app-writer")
    found.answers[STRANGER] = _of("usr_bob", "app-reader")
    return found


def _app(service: Service, every: float = 60) -> Any:
    built = server.build_passthrough(service.connect, every, way=Way(PUBLIC))
    return transport.http_app(
        built,
        path="/mcp",
        host="127.0.0.1",
        security=transport.transport_security("127.0.0.1", [], []),
        token=None,
        callers=server.callers_of(built),
        protected=transport.Protected(PUBLIC, "http://127.0.0.1:4444"),
    )


def test_a_renewed_token_goes_on_in_the_session(two_apps: Service) -> None:
    with TestClient(_app(two_apps), base_url="http://127.0.0.1:8000") as client:
        opened = client.post(
            "/mcp",
            json=INITIALIZE,
            headers={**MCP_HEADERS, "Authorization": f"Bearer {FIRST}"},
        )
        assert opened.status_code == 200
        session = opened.headers["mcp-session-id"]
        for token, status in (
            (RENEWED, 200),
            (WRITER, 404),
            (STRANGER, 404),
            (FIRST, 200),
        ):
            answer = client.post(
                "/mcp",
                json=PING,
                headers={
                    **MCP_HEADERS,
                    "Authorization": f"Bearer {token}",
                    "Mcp-Session-Id": session,
                    "Mcp-Protocol-Version": "2025-06-18",
                },
            )
            assert answer.status_code == status, token


async def test_the_subject_is_of_user_and_app(two_apps: Service) -> None:
    store = Callers(two_apps.connect, lambda _: (), 60, way=Way(PUBLIC))
    first, renewed = await store.ask(FIRST), await store.ask(RENEWED)
    writer, stranger = await store.ask(WRITER), await store.ask(STRANGER)
    assert first is not renewed
    assert first.subject == renewed.subject
    assert len({first.subject, writer.subject, stranger.subject}) == 3
    for caller in (first, writer, stranger):
        assert caller.subject != caller.id
        assert caller.user_id is not None
        assert caller.user_id not in caller.subject


async def test_a_changed_list_reaches_both_tokens_of_an_app(
    two_apps: Service,
) -> None:
    received: dict[str, list[str]] = {FIRST: [], RENEWED: [], WRITER: []}

    @asynccontextmanager
    async def listening(url: str, token: str) -> AsyncIterator[Client]:
        async def handler(message: Any) -> None:
            method = getattr(getattr(message, "root", message), "method", None)
            if method is not None:
                received[token].append(method)

        http = create_mcp_http_client(headers={"Authorization": f"Bearer {token}"})
        connection = streamable_http_client(url, http_client=http)
        async with (
            http,
            Client(connection, mode="legacy", message_handler=handler) as client,
        ):
            yield client

    with serving(_app(two_apps, every=0.3)) as url:
        async with (
            listening(url, FIRST) as first,
            listening(url, RENEWED) as renewed,
            listening(url, WRITER) as writer,
        ):
            for client in (first, renewed, writer):
                assert SHARE not in await names(client)
            two_apps.answers[FIRST] = _of("usr_alice", "app-reader", me_with(SHARE))
            await anyio.sleep(0.35)
            assert SHARE in await names(first)
            with anyio.fail_after(3):
                while LIST_CHANGED not in received[RENEWED]:
                    await anyio.sleep(0.01)
            assert LIST_CHANGED in received[FIRST]
            await names(writer)
            await anyio.sleep(0.1)
    assert LIST_CHANGED not in received[WRITER]
