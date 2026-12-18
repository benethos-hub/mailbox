"""A server whose callers each bring their own token, with a real client
per caller over HTTP: each lists its own tools, and each call reaches the
service with its caller's token."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

import pytest
from mcp.client import Client
from mcp.client.streamable_http import create_mcp_http_client, streamable_http_client

from benethos_mailbox_mcp import server, transport

from .callers_helpers import ALICE, BOB, Service
from .http_helpers import serving
from .rights_helpers import ME

FOLDERS = "/v1/accounts/acc_1/folders"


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
