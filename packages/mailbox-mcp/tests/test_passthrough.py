"""A server whose callers each bring their own token, with a real client
per caller over HTTP: each lists its own tools, and each call reaches the
service with its caller's token."""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

import anyio
import pytest
from mcp.client import Client
from mcp.client.streamable_http import create_mcp_http_client, streamable_http_client

from benethos_mailbox_common.values import secret
from benethos_mailbox_mcp import server, transport

from .callers_helpers import ALICE, BOB, Service
from .http_helpers import serving
from .rights_helpers import LIST_CHANGED, ME, me_with

FOLDERS = "/v1/accounts/acc_1/folders"
SHARE = "share_attachment"


def app_of(service: Service, every: float = 60) -> Any:
    built = server.build_passthrough(service.connect, every)
    return transport.http_app(
        built,
        path="/mcp",
        host="127.0.0.1",
        security=transport.transport_security("127.0.0.1", [], []),
        token=None,
        callers=server.callers_of(built),
    )


@asynccontextmanager
async def connected(url: str, token: str) -> AsyncIterator[Client]:
    http = create_mcp_http_client(headers={"Authorization": f"Bearer {token}"})
    async with http, Client(streamable_http_client(url, http_client=http)) as client:
        yield client


async def names(client: Client) -> list[str]:
    return [tool.name for tool in (await client.list_tools()).tools]


@pytest.fixture
def service() -> Service:
    """Alice reads, Bob may do nothing on any account."""
    found = Service()
    found.answers[BOB] = (200, {**ME, "user_id": "usr_bob", "accounts": []})
    found.routes[FOLDERS] = [
        {"id": "f1", "name": "Inbox", "role": "inbox", "unread": 2, "total": 5}
    ]
    return found


async def test_each_caller_lists_and_calls_as_itself(service: Service) -> None:
    with serving(app_of(service)) as url:
        async with connected(url, ALICE) as alice, connected(url, BOB) as bob:
            assert "list_folders" in await names(alice)
            assert "list_folders" not in await names(bob)
            assert "server_status" in await names(bob)

            mine = await alice.call_tool("list_folders", {"account_id": "acc_1"})
            assert not mine.is_error
            theirs = await bob.call_tool("list_folders", {"account_id": "acc_1"})
            assert theirs.is_error
            said = "".join(getattr(part, "text", "") for part in theirs.content)
            assert said.startswith("list_folders is not offered to this token now")
            await bob.call_tool("list_accounts", {})
    reached = [(token, path) for token, path in service.calls if path == FOLDERS]
    assert reached == [(ALICE, FOLDERS)]
    # list_accounts reads /v1/me: once more for Bob, with Bob's token.
    assert service.calls.count((BOB, "/v1/me")) == 2
    assert service.calls.count((ALICE, "/v1/me")) == 1


async def test_a_caller_whose_rights_grew_is_told_alone(service: Service) -> None:
    """After the interval a caller's next request asks again. Its own
    connection learns that its list changed, another caller's does not."""
    received: dict[str, list[str]] = {ALICE: [], BOB: []}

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

    with serving(app_of(service, every=0.3)) as url:
        async with listening(url, ALICE) as alice, listening(url, BOB) as bob:
            assert SHARE not in await names(alice)
            await names(bob)
            service.answers[ALICE] = (200, {**me_with(SHARE), "user_id": "usr_alice"})
            await anyio.sleep(0.35)
            assert SHARE in await names(alice)
            with anyio.fail_after(3):
                while LIST_CHANGED not in received[ALICE]:
                    await anyio.sleep(0.01)
            await names(bob)
            await anyio.sleep(0.1)
    assert LIST_CHANGED not in received[BOB]


async def test_server_status_tells_each_caller_its_tools(service: Service) -> None:
    with serving(app_of(service)) as url:
        async with connected(url, ALICE) as alice, connected(url, BOB) as bob:
            told = {}
            for name, client in (("alice", alice), ("bob", bob)):
                result = await client.call_tool("server_status", {"details": True})
                text = "".join(getattr(part, "text", "") for part in result.content)
                told[name] = dict(
                    line.strip().split(": ", 1)
                    for line in text.splitlines()
                    if ": " in line
                )
    assert "list_folders" in told["alice"]["tools_offered"]
    assert "list_folders" not in told["bob"]["tools_offered"]
    for each in told.values():
        assert each["token_set"] == "yes"
        assert each["token_valid"] == "yes"
        assert each["reachable"] == "yes"
        assert each["service_version"] == "0.0.0"


async def test_the_log_names_the_user_and_never_the_token(
    service: Service, caplog: pytest.LogCaptureFixture
) -> None:
    """Through the door, the list, a call of a tool not offered and one
    that fails, at DEBUG: lines name the caller's user, none the token or
    its digest. A refused token has no user, and its line says no more."""
    with caplog.at_level(logging.DEBUG), serving(app_of(service)) as url:
        async with connected(url, ALICE) as alice, connected(url, BOB) as bob:
            await names(alice)
            await alice.call_tool(
                "get_message", {"account_id": "acc_1", "message_id": "m1"}
            )
            await bob.call_tool("list_folders", {"account_id": "acc_1"})
        # The client's 401, inside the groups of its task groups.
        with pytest.raises(ExceptionGroup):
            async with connected(url, "a-wrong-token") as stranger:
                await names(stranger)
    for token in (ALICE, BOB, "a-wrong-token"):
        assert token not in caplog.text
        assert secret.digest(token) not in caplog.text
    lines = [record.getMessage() for record in caplog.records]
    assert any(
        line.startswith("tool get_message failed for user usr_alice: ")
        for line in lines
    )
    assert (
        "a call of list_folders for user usr_bob, which this token is not offered now"
        in lines
    )
    assert "the service refused a token (HTTP 401)" in lines
