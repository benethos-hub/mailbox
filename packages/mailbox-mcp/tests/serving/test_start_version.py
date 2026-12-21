"""The service's version as the start of the server asked it."""

from __future__ import annotations

from collections.abc import Callable

import anyio
import httpx
import pytest
from mcp.server.mcpserver import MCPServer

from benethos_mailbox_client import MailboxClient
from benethos_mailbox_mcp.serving import server

from ..rights_helpers import connected

# The version ask of the start, which conftest.py replaces for every test.
ASK_THE_VERSION = server.service_version
ME = {
    "user_id": "usr_1",
    "name": "Claude",
    "accounts": [
        {
            "id": "acc_1",
            "email": "me@example.com",
            "display_name": "Me",
            "operations": ["list_folders"],
        }
    ],
    "operations": [],
}


def _service(
    health: httpx.Response, later: anyio.Event | None = None
) -> Callable[[], MailboxClient]:
    """A service that names its operations and answers its health with
    ``health``. With ``later`` only the first health is answered at once,
    every other waits for it."""
    asked: list[str] = []

    async def answer(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/v1/health":
            asked.append(request.url.path)
            if later is not None and len(asked) > 1:
                await later.wait()
            return health
        return httpx.Response(200, json=ME)

    def connect() -> MailboxClient:
        return MailboxClient(
            "https://mail.test", "tok", transport=httpx.MockTransport(answer)
        )

    return connect


async def _first_status(built: MCPServer) -> str:
    with anyio.fail_after(10):
        async with connected(built) as client:
            answer = await client.session.call_tool("server_status", {"details": True})
    return answer.content[0].text


def test_the_first_status_names_the_version_the_start_saw(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Over stdio a client's first call can come before the lifespan's
    own look at the service has an answer. The version the start asked
    is there already: every health after the start's waits until the
    test ends, so no look has answered."""
    monkeypatch.setattr(server, "service_version", ASK_THE_VERSION)
    health = httpx.Response(200, json={"status": "ok", "version": "9.9.9"})
    built = server.start(
        _service(health, later=anyio.Event()),
        0,
        transport="stdio",
        url="https://mail.test",
        token_set=True,
    )
    assert "service_version: 9.9.9" in anyio.run(_first_status, built)


def test_a_start_goes_on_without_the_version(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(server, "service_version", ASK_THE_VERSION)
    failed = httpx.Response(500, json={"error": {"code": "internal", "message": "x"}})
    built = server.start(
        _service(failed),
        0,
        transport="stdio",
        url="https://mail.test",
        token_set=True,
    )
    status = anyio.run(_first_status, built)
    assert "service_version: unknown" in status
    assert "tools_offered: list_accounts, list_folders, server_status" in status
