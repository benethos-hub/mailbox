"""The whole way of a server whose callers each bring their own token,
once: the real app under uvicorn, the service mocked, a real client per
caller. It fails when a release of the MCP library changes how a request
reaches a handler: the caller travels in the request's scope."""

from __future__ import annotations

import anyio
import httpx

from .callers_helpers import ALICE, BOB, FOLDERS, Service, app_of, connected, names
from .http_helpers import serving
from .rights_helpers import ME

INITIALIZE = {
    "jsonrpc": "2.0",
    "id": 1,
    "method": "initialize",
    "params": {
        "protocolVersion": "2025-06-18",
        "capabilities": {},
        "clientInfo": {"name": "test", "version": "0"},
    },
}
MCP_HEADERS = {"Accept": "application/json, text/event-stream"}


async def knock(url: str, token: str | None) -> int:
    headers = dict(MCP_HEADERS)
    if token is not None:
        headers["Authorization"] = f"Bearer {token}"
    async with httpx.AsyncClient() as http:
        answer = await http.post(url, json=INITIALIZE, headers=headers)
    return answer.status_code


async def test_the_whole_way_once() -> None:
    service = Service()
    service.answers[BOB] = (200, {**ME, "user_id": "usr_bob", "accounts": []})
    service.routes[FOLDERS] = []
    with serving(app_of(service, every=0.3)) as url:
        assert await knock(url, None) == 401
        assert await knock(url, "a-wrong-token") == 401
        assert await knock(url, "a-wrong-token") == 401
        assert service.asked.get("a-wrong-token") == 1

        async with connected(url, ALICE) as alice, connected(url, BOB) as bob:
            assert "list_folders" in await names(alice)
            assert "list_folders" not in await names(bob)
            await alice.call_tool("list_folders", {"account_id": "acc_1"})
            await bob.call_tool("list_accounts", {})
        assert (ALICE, FOLDERS) in service.calls
        assert (BOB, FOLDERS) not in service.calls

        del service.answers[ALICE]
        await anyio.sleep(0.35)
        assert await knock(url, ALICE) == 401
        assert await knock(url, BOB) == 200
