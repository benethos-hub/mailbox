"""How many MCP sessions a user keeps open: one more is refused at the
door, and one that ended makes room."""

from __future__ import annotations

import json
import logging
from typing import Any

import pytest
from mcp.server.streamable_http_manager import DEFAULT_SESSION_IDLE_TIMEOUT
from starlette.testclient import TestClient

from benethos_mailbox_mcp.serving import sessions as module
from benethos_mailbox_mcp.serving.sessions import Sessions, opens

from ..callers_helpers import ALICE, BOB, Service, app_of
from ..clocks import Seconds
from .http_helpers import INITIALIZE, MCP_HEADERS, PING

# A request of the protocol 2026-07-28, which stands alone.
LIST_ALONE = {
    "jsonrpc": "2.0",
    "id": 1,
    "method": "tools/list",
    "params": {
        "_meta": {
            "io.modelcontextprotocol/protocolVersion": "2026-07-28",
            "io.modelcontextprotocol/clientCapabilities": {},
        }
    },
}


def _scope(session: str | None = None, method: str = "POST") -> dict[str, Any]:
    headers = [] if session is None else [(b"mcp-session-id", session.encode())]
    return {"type": "http", "method": method, "headers": headers}


async def _request(
    held: Sessions,
    user: str,
    session: str | None = None,
    *,
    method: str = "POST",
    status: int = 200,
    given: str | None = None,
) -> None:
    async def app(scope: Any, receive: Any, send: Any) -> None:
        headers = [] if given is None else [(b"Mcp-Session-Id", given.encode())]
        start = {"type": "http.response.start", "status": status, "headers": headers}
        await send(start)
        await send({"type": "http.response.body", "body": b""})

    async def nothing(message: Any = None) -> Any:
        return None

    await held.serve(user, app, _scope(session, method), nothing, nothing)


@pytest.fixture
def clock() -> Seconds:
    return Seconds()


@pytest.fixture
def held(clock: Seconds, monkeypatch: pytest.MonkeyPatch) -> Sessions:
    monkeypatch.setattr(module, "MOST_PER_USER", 2)
    return Sessions(clock)


async def _two_open(held: Sessions) -> None:
    for name in ("one", "two"):
        assert not held.full("alice")
        await _request(held, "alice", given=name)
    assert held.full("alice")


async def test_each_user_has_its_own_share(held: Sessions) -> None:
    await _two_open(held)
    assert not held.full("bob")


@pytest.mark.parametrize(
    ("method", "status", "room"),
    [("DELETE", 200, True), ("POST", 404, True), ("DELETE", 405, False)],
)
async def test_an_ended_session_makes_room(
    held: Sessions, method: str, status: int, room: bool
) -> None:
    await _two_open(held)
    await _request(held, "alice", "one", method=method, status=status)
    assert held.full("alice") is not room


async def test_a_session_in_use_is_not_idle(held: Sessions, clock: Seconds) -> None:
    await _two_open(held)
    clock.now += DEFAULT_SESSION_IDLE_TIMEOUT - 1
    await _request(held, "alice", "one")
    clock.now += 1
    assert not held.full("alice")
    await _request(held, "alice", given="three")
    assert held.full("alice")


async def test_a_request_that_opens_none_is_not_kept(held: Sessions) -> None:
    for status, given in ((400, "refused"), (200, None)):
        for _ in range(3):
            await _request(held, "alice", status=status, given=given)
            assert not held.full("alice")


async def test_an_unknown_session_refused_is_not_counted(held: Sessions) -> None:
    for name in ("a", "b", "c"):
        await _request(held, "alice", name, status=400)
    assert not held.full("alice")


async def test_an_id_nobody_opened_is_not_kept(held: Sessions) -> None:
    for name in ("a", "b", "c", "x" * 4000):
        await _request(held, "alice", name, status=200)
    assert not held.full("alice")
    assert held._open == {}


async def test_requests_under_way_count_and_an_error_gives_the_place_back(
    held: Sessions,
) -> None:
    seen: list[bool] = []

    async def failing(scope: Any, receive: Any, send: Any) -> None:
        seen.append(held.full("alice"))
        raise RuntimeError("cut off")

    async def nothing(message: Any = None) -> Any:
        return None

    await _request(held, "alice", given="one")
    with pytest.raises(RuntimeError):
        await held.serve("alice", failing, _scope(), nothing, nothing)
    assert seen == [True]
    assert not held.full("alice")


def test_a_request_of_the_protocol_without_sessions_opens_none() -> None:
    version = b"mcp-protocol-version"
    for value, opened in ((b"2025-06-18", True), (b"2026-07-28", False)):
        assert opens({"headers": [(version, value)]}) is opened
    assert opens(_scope())
    assert not opens(_scope("one"))


def test_one_session_more_is_429_for_that_user_alone(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setattr(module, "MOST_PER_USER", 2)
    service = Service()

    def post(client: TestClient, token: str, body: Any, **extra: str) -> Any:
        headers = {**MCP_HEADERS, "Authorization": f"Bearer {token}", **extra}
        return client.post("/mcp", json=body, headers=headers)

    with TestClient(app_of(service), base_url="http://127.0.0.1:8000") as client:
        opened = [post(client, ALICE, INITIALIZE) for _ in range(2)]
        assert [each.status_code for each in opened] == [200, 200]
        with caplog.at_level(logging.WARNING):
            refused = post(client, ALICE, INITIALIZE)
        assert refused.status_code == 429
        assert refused.headers["retry-after"] == "60"
        assert json.loads(refused.content)["error"]["code"] == "rate_limited"
        assert "too many open sessions for user usr_alice" in caplog.text
        assert post(client, BOB, INITIALIZE).status_code == 200
        first = {
            "Mcp-Session-Id": opened[0].headers["mcp-session-id"],
            "Mcp-Protocol-Version": "2025-06-18",
        }
        assert post(client, ALICE, PING, **first).status_code == 200
        # The library heeds no id of a session in the protocol without
        # them, so a made-up one takes no place.
        for number in range(5):
            alone = {
                "Mcp-Session-Id": f"made-up-{number}",
                "Mcp-Protocol-Version": "2026-07-28",
                "Mcp-Method": "tools/list",
            }
            assert post(client, BOB, LIST_ALONE, **alone).status_code == 200
        assert post(client, BOB, INITIALIZE).status_code == 200
        ended = client.delete(
            "/mcp", headers={"Authorization": f"Bearer {ALICE}", **first}
        )
        assert ended.status_code == 200
        assert post(client, ALICE, INITIALIZE).status_code == 200
