"""The door of a server whose callers each bring their own token: who
gets in, what the others get, and how often the service is asked."""

from __future__ import annotations

import json
from typing import Any

import pytest
from starlette.testclient import TestClient

from benethos_mailbox_mcp import callers, server, transport
from benethos_mailbox_mcp.callers import IN_SCOPE, Callers

from .callers_helpers import ALICE, BOB, Service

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
PING = {"jsonrpc": "2.0", "id": 2, "method": "ping"}
MCP_HEADERS = {"Accept": "application/json, text/event-stream"}


def offer(operations: set[str] | None) -> tuple[str, ...]:
    return ("server_status",)


@pytest.fixture
def service() -> Service:
    return Service()


@pytest.fixture
def store(service: Service) -> Callers:
    return Callers(service.connect, offer, 60)


class Passed:
    """The scopes the app behind the door saw."""

    def __init__(self) -> None:
        self.scopes: list[dict[str, Any]] = []

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        self.scopes.append(scope)
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b"ok"})


async def knock(
    store: Callers,
    authorization: bytes | None,
    scope_type: str = "http",
    inner: Passed | None = None,
) -> dict[str, Any]:
    sent: list[dict[str, Any]] = []

    async def send(message: dict[str, Any]) -> None:
        sent.append(message)

    async def receive() -> dict[str, Any]:
        return {"type": "http.request"}

    headers = [] if authorization is None else [(b"authorization", authorization)]
    app = transport.caller_door(inner or Passed(), store)
    await app({"type": scope_type, "headers": headers}, receive, send)
    start = next((m for m in sent if m["type"] == "http.response.start"), None)
    return {
        "status": start["status"] if start else None,
        "headers": dict(start["headers"]) if start else {},
        "body": b"".join(m.get("body", b"") for m in sent),
        "sent": sent,
    }


def bearer(token: str) -> bytes:
    return f"Bearer {token}".encode()


async def test_a_token_the_service_takes_passes_as_its_caller(
    store: Callers, service: Service
) -> None:
    inner = Passed()
    answer = await knock(store, bearer(ALICE), inner=inner)
    assert answer["status"] == 200
    [scope] = inner.scopes
    caller = scope[IN_SCOPE]
    assert caller.user_id == "usr_alice"
    user = scope["user"]
    assert user.access_token.client_id == caller.id
    assert user.access_token.subject == caller.id
    assert user.access_token.token == ""
    added = {key: value for key, value in scope.items() if key != "headers"}
    assert ALICE not in repr(added) + repr(vars(user.access_token))
    await knock(store, bearer(ALICE))
    assert service.asked == {ALICE: 1}


@pytest.mark.parametrize(
    "value",
    [
        None,
        b"Basic " + ALICE.encode(),
        ALICE.encode(),
        b"Bearer ",
        b"Bearer " + b"a" * (transport.MOST_TOKEN_BYTES + 1),
        b"Bearer token\x7fwith-a-control",
        "Bearer token-\u00e4".encode(),
    ],
)
async def test_no_usable_token_is_refused_without_asking(
    store: Callers, service: Service, value: bytes | None
) -> None:
    answer = await knock(store, value)
    assert answer["status"] == 401
    assert answer["headers"][b"www-authenticate"] == b"Bearer"
    assert json.loads(answer["body"])["error"]["code"] == "unauthorized"
    assert service.asked == {}


async def test_the_longest_token_is_still_asked_for(
    store: Callers, service: Service
) -> None:
    token = "a" * transport.MOST_TOKEN_BYTES
    assert (await knock(store, bearer(token)))["status"] == 401
    assert service.asked == {token: 1}


async def test_a_wrong_token_is_asked_for_once(
    store: Callers, service: Service
) -> None:
    for _ in range(3):
        assert (await knock(store, bearer("a-wrong-token")))["status"] == 401
    assert service.asked == {"a-wrong-token": 1}


async def test_a_missing_and_a_wrong_token_get_the_same_answer(
    store: Callers,
) -> None:
    missing = await knock(store, None)
    wrong = await knock(store, bearer("a-wrong-token"))
    assert missing["sent"] == wrong["sent"]


async def test_a_limit_of_the_service_is_429_with_its_wait(
    store: Callers, service: Service
) -> None:
    limited = {"error": {"code": "rate_limited", "message": "a word of the service"}}
    service.answers[ALICE] = (429, limited)
    answer = await knock(store, bearer(ALICE))
    assert answer["status"] == 429
    assert answer["headers"][b"retry-after"] == b"7"
    assert json.loads(answer["body"])["error"]["code"] == "rate_limited"
    assert b"a word of the service" not in answer["body"]


async def test_a_service_away_is_503_with_a_wait(
    store: Callers, service: Service
) -> None:
    service.down = True
    answer = await knock(store, bearer(ALICE))
    assert answer["status"] == 503
    assert answer["headers"][b"retry-after"] == b"5"
    assert json.loads(answer["body"])["error"]["code"] == "service_unavailable"
    assert service.asked == {ALICE: 1}


async def test_too_many_asked_at_once_is_503(
    store: Callers, service: Service, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(callers, "AT_ONCE", 0)
    answer = await knock(store, bearer(ALICE))
    assert answer["status"] == 503
    assert answer["headers"][b"retry-after"] == b"1"
    assert service.asked == {}


async def test_lifespan_passes_and_a_websocket_is_closed(store: Callers) -> None:
    inner = Passed()
    await knock(store, None, "lifespan", inner)
    assert len(inner.scopes) == 1
    closed = await knock(store, bearer(ALICE), "websocket", inner)
    assert closed["sent"] == [{"type": "websocket.close", "code": 1008}]
    assert len(inner.scopes) == 1


def test_a_session_belongs_to_the_caller_that_opened_it(service: Service) -> None:
    """The MCP library ties a session to the user that opened it, and the
    door makes each caller a user of its own."""
    store = Callers(service.connect, offer, 60)
    app = transport.http_app(
        server.build_server([], lambda: service.connect(ALICE)),
        path="/mcp",
        host="127.0.0.1",
        security=transport.transport_security("127.0.0.1", [], []),
        token=None,
        callers=store,
    )
    with TestClient(app, base_url="http://127.0.0.1:8000") as client:
        opened = client.post(
            "/mcp",
            json=INITIALIZE,
            headers={**MCP_HEADERS, "Authorization": f"Bearer {ALICE}"},
        )
        assert opened.status_code == 200
        session = opened.headers["mcp-session-id"]
        for token, status in ((BOB, 404), (ALICE, 200)):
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
            assert answer.status_code == status
