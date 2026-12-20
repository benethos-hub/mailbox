"""Callers in the way oauth over HTTP: the token an app gets on renewal
goes on in the session the last one opened, another app of the same
user does not, the notice of a changed tool list reaches every stream
of that user and app, server_status tells each its tools, a connection
with the right makes a link to an attachment, and the log names user
and app, never a token."""

from __future__ import annotations

import logging
import time
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from typing import Any

import anyio
import pytest
from mcp.client import Client
from mcp.client.streamable_http import create_mcp_http_client, streamable_http_client
from starlette.testclient import TestClient

from benethos_mailbox_common.values import secret
from benethos_mailbox_mcp import protected, server, transport
from benethos_mailbox_mcp.callers import Callers, Way

from .callers_helpers import SHARE, Service, connected, names
from .clocks import Seconds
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
LINKS = "/v1/accounts/acc_1/messages/msg_1/attachments/att_0/links"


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


def _app(service: Service, clock: Callable[[], float] = time.monotonic) -> Any:
    built = server.build_passthrough(service.connect, 60, way=Way(PUBLIC), clock=clock)
    return transport.http_app(
        built,
        path="/mcp",
        host="127.0.0.1",
        security=transport.transport_security("127.0.0.1", [], []),
        token=None,
        callers=server.callers_of(built),
        protected=protected.Protected(PUBLIC, "http://127.0.0.1:4444"),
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
    two_apps: Service, caplog: pytest.LogCaptureFixture
) -> None:
    """Both tokens of the app are told, the other app's is not: the
    server tells two clients."""
    received: dict[str, list[str]] = {FIRST: [], RENEWED: [], WRITER: []}
    told = anyio.Event()
    clock = Seconds()

    @asynccontextmanager
    async def listening(url: str, token: str) -> AsyncIterator[Client]:
        async def handler(message: Any) -> None:
            method = getattr(getattr(message, "root", message), "method", None)
            if method is not None:
                received[token].append(method)
            if token == RENEWED and method == LIST_CHANGED:
                told.set()

        http = create_mcp_http_client(headers={"Authorization": f"Bearer {token}"})
        connection = streamable_http_client(url, http_client=http)
        async with (
            http,
            Client(connection, mode="legacy", message_handler=handler) as client,
        ):
            yield client

    with caplog.at_level(logging.INFO), serving(_app(two_apps, clock)) as url:
        async with (
            listening(url, FIRST) as first,
            listening(url, RENEWED) as renewed,
            listening(url, WRITER) as writer,
        ):
            for client in (first, renewed, writer):
                assert SHARE not in await names(client)
            two_apps.answers[FIRST] = _of("usr_alice", "app-reader", me_with(SHARE))
            clock.now += 60
            assert SHARE in await names(first)
            with anyio.fail_after(3):
                await told.wait()
            assert LIST_CHANGED in received[FIRST]
            await names(writer)
    assert LIST_CHANGED not in received[WRITER]
    changed = [
        r.getMessage() for r in caplog.records if "tools changed" in r.getMessage()
    ]
    assert len(changed) == 1
    assert ", 2 clients told" in changed[0]


async def test_server_status_tells_a_connection_its_tools(two_apps: Service) -> None:
    with serving(_app(two_apps)) as url:
        async with connected(url, FIRST) as first:
            listed = await names(first)
            result = await first.call_tool("server_status", {"details": True})
    text = "".join(getattr(part, "text", "") for part in result.content)
    told = dict(
        line.strip().split(": ", 1) for line in text.splitlines() if ": " in line
    )
    assert "list_folders" in told["tools_offered"]
    assert told["tools_offered"].split(", ") == listed
    assert told["token_set"] == "yes"
    assert told["token_valid"] == "yes"
    assert PUBLIC not in text
    assert "app-reader" not in text


async def test_the_log_names_user_and_app_never_a_token(
    two_apps: Service, caplog: pytest.LogCaptureFixture
) -> None:
    two_apps.answers[WRITER] = _of("usr_alice", "app-writer", {**ME, "accounts": []})
    with caplog.at_level(logging.DEBUG), serving(_app(two_apps)) as url:
        async with connected(url, FIRST) as first, connected(url, WRITER) as writer:
            await first.call_tool(
                "get_message", {"account_id": "acc_1", "message_id": "m1"}
            )
            await writer.call_tool("list_folders", {"account_id": "acc_1"})
    for token in (FIRST, WRITER):
        assert token not in caplog.text
        assert secret.digest(token) not in caplog.text
    for user, app in (("usr_alice", "app-reader"), ("usr_alice", "app-writer")):
        assert secret.digest(f"{user}\n{app}") not in caplog.text
    lines = [record.getMessage() for record in caplog.records]
    assert any(
        line.startswith(
            "tool get_message failed for user usr_alice through app app-reader: "
        )
        for line in lines
    )
    assert (
        "a call of list_folders for user usr_alice through app app-writer, "
        "which this token is not offered now"
    ) in lines


async def test_a_connection_with_the_right_shares_an_attachment(
    two_apps: Service,
) -> None:
    """The service lets a connected app make a link: the tool is offered
    to a connection with the right, and the link is handed on."""
    two_apps.answers[FIRST] = _of("usr_alice", "app-reader", me_with(SHARE))
    secret_part = "s" * 64
    two_apps.routes[LINKS] = {
        "url": f"https://mail.test/v1/links/{secret_part}",
        "expires_at": "2026-12-18T12:02:00Z",
        "content_type": "application/pdf",
        "size": 2048,
        "filename": "Report.pdf",
    }
    with serving(_app(two_apps)) as url:
        async with connected(url, FIRST) as first, connected(url, WRITER) as writer:
            assert SHARE in await names(first)
            assert SHARE not in await names(writer)
            result = await first.call_tool(
                SHARE,
                {
                    "account_id": "acc_1",
                    "message_id": "msg_1",
                    "attachment_id": "att_0",
                },
            )
    assert not result.is_error
    text = "".join(getattr(part, "text", "") for part in result.content)
    assert f"URL: https://mail.test/v1/links/{secret_part}" in text
    assert (FIRST, LINKS) in two_apps.calls
