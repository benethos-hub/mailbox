"""The door of a server whose callers each bring their own token: who
gets in, what the others get, and how often the service is asked."""

from __future__ import annotations

import json
import logging
from typing import Any

import anyio
import pytest
from mcp.server.transport_security import TransportSecuritySettings
from starlette.testclient import TestClient

from benethos_mailbox_mcp import callers, server, transport
from benethos_mailbox_mcp.callers import IN_SCOPE, Callers
from benethos_mailbox_mcp.errors import ConfigurationError

from .callers_helpers import ALICE, BOB, Service
from .clocks import Seconds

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
# Host and Origin checked by no one, as for a server bound to all addresses.
UNCHECKED = TransportSecuritySettings(enable_dns_rebinding_protection=False)


def offer(operations: set[str] | None) -> tuple[str, ...]:
    return ("server_status",)


@pytest.fixture
def fake() -> Service:
    return Service()


@pytest.fixture
def door(fake: Service) -> Callers:
    return Callers(fake.connect, offer, 60)


class Passed:
    """The scopes the app behind the door saw."""

    def __init__(self) -> None:
        self.scopes: list[dict[str, Any]] = []

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        self.scopes.append(scope)
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b"ok"})


async def knock(
    door: Callers,
    authorization: bytes | None,
    scope_type: str = "http",
    inner: Passed | None = None,
    security: TransportSecuritySettings = UNCHECKED,
    host: bytes | None = None,
    app: Any = None,
) -> dict[str, Any]:
    sent: list[dict[str, Any]] = []

    async def send(message: dict[str, Any]) -> None:
        sent.append(message)

    async def receive() -> dict[str, Any]:
        return {"type": "http.request"}

    headers = [] if authorization is None else [(b"authorization", authorization)]
    if host is not None:
        headers.append((b"host", host))
    if app is None:
        app = transport.caller_door(inner or Passed(), door, security=security)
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
    door: Callers, fake: Service
) -> None:
    inner = Passed()
    answer = await knock(door, bearer(ALICE), inner=inner)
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
    await knock(door, bearer(ALICE))
    assert fake.asked == {ALICE: 1}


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
    door: Callers, fake: Service, value: bytes | None
) -> None:
    answer = await knock(door, value)
    assert answer["status"] == 401
    assert answer["headers"][b"www-authenticate"] == b"Bearer"
    assert json.loads(answer["body"])["error"]["code"] == "unauthorized"
    assert fake.asked == {}


async def test_the_longest_token_is_still_asked_for(
    door: Callers, fake: Service
) -> None:
    token = "a" * transport.MOST_TOKEN_BYTES
    assert (await knock(door, bearer(token)))["status"] == 401
    assert fake.asked == {token: 1}


async def test_a_wrong_token_is_asked_for_once(door: Callers, fake: Service) -> None:
    for _ in range(3):
        assert (await knock(door, bearer("a-wrong-token")))["status"] == 401
    assert fake.asked == {"a-wrong-token": 1}


async def test_a_missing_and_a_wrong_token_get_the_same_answer(
    door: Callers,
) -> None:
    missing = await knock(door, None)
    wrong = await knock(door, bearer("a-wrong-token"))
    assert missing["sent"] == wrong["sent"]


async def test_a_limit_of_the_service_is_429_with_its_wait(
    door: Callers, fake: Service
) -> None:
    limited = {"error": {"code": "rate_limited", "message": "a word of the service"}}
    fake.answers[ALICE] = (429, limited)
    answer = await knock(door, bearer(ALICE))
    assert answer["status"] == 429
    assert answer["headers"][b"retry-after"] == b"7"
    assert json.loads(answer["body"])["error"]["code"] == "rate_limited"
    assert b"a word of the service" not in answer["body"]


async def test_a_service_away_is_503_with_a_wait(door: Callers, fake: Service) -> None:
    fake.down = True
    answer = await knock(door, bearer(ALICE))
    assert answer["status"] == 503
    assert answer["headers"][b"retry-after"] == b"5"
    assert json.loads(answer["body"])["error"]["code"] == "service_unavailable"
    assert fake.asked == {ALICE: 1}


async def test_an_error_of_the_service_is_503_with_a_wait(
    door: Callers, fake: Service
) -> None:
    said = {"error": {"code": "internal", "message": "words of the service"}}
    fake.answers[ALICE] = (500, said)
    answer = await knock(door, bearer(ALICE))
    assert answer["status"] == 503
    assert answer["headers"][b"retry-after"] == b"5"
    assert json.loads(answer["body"])["error"]["code"] == "service_unavailable"
    assert b"words of the service" not in answer["body"]
    assert b"internal" not in answer["body"]


async def test_too_many_asked_at_once_is_503(
    door: Callers, fake: Service, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(callers, "AT_ONCE", 0)
    answer = await knock(door, bearer(ALICE))
    assert answer["status"] == 503
    assert answer["headers"][b"retry-after"] == b"1"
    assert fake.asked == {}


async def test_a_known_caller_passes_while_strangers_fill_the_door(
    fake: Service,
) -> None:
    clock = Seconds()
    door = Callers(fake.connect, offer, 60, clock=clock)
    assert (await knock(door, bearer(ALICE)))["status"] == 200
    clock.now += 60
    fake.gate = anyio.Event()
    fake.ungated = {ALICE}
    async with anyio.create_task_group() as tasks:
        for number in range(callers.AT_ONCE):
            tasks.start_soon(knock, door, bearer(f"token-{number}"))
        await anyio.wait_all_tasks_blocked()
        assert (await knock(door, bearer("one-stranger-more")))["status"] == 503
        assert (await knock(door, bearer(ALICE)))["status"] == 200
        fake.gate.set()


async def test_a_host_refused_is_answered_before_its_token_is_asked_for(
    door: Callers, fake: Service
) -> None:
    loopback = transport.transport_security("127.0.0.1", [], [])
    for token in ("token-0", "token-1", "token-2"):
        answer = await knock(
            door, bearer(token), security=loopback, host=b"rebound.example"
        )
        assert answer["status"] == 421
    assert fake.asked == {}
    answer = await knock(door, bearer(ALICE), security=loopback, host=b"127.0.0.1:8000")
    assert answer["status"] == 200


async def test_why_the_service_could_not_be_asked_is_logged_once(
    caplog: pytest.LogCaptureFixture,
) -> None:
    def refusing(token: str) -> Any:
        raise ConfigurationError("refused address")

    door = Callers(refusing, offer, 60)
    app = transport.caller_door(Passed(), door, security=UNCHECKED)
    with caplog.at_level(logging.WARNING):
        for token in ("token-0", "token-1"):
            assert (await knock(door, bearer(token), app=app))["status"] == 503
    said = [r.getMessage() for r in caplog.records if r.name.endswith("transport")]
    assert said == [
        "could not ask mailbox-service about a token: the REST client is not configured"
    ]


async def test_lifespan_passes_and_a_websocket_is_closed(door: Callers) -> None:
    inner = Passed()
    await knock(door, None, "lifespan", inner)
    assert len(inner.scopes) == 1
    closed = await knock(door, bearer(ALICE), "websocket", inner)
    assert closed["sent"] == [{"type": "websocket.close", "code": 1008}]
    assert len(inner.scopes) == 1


def test_a_session_belongs_to_the_caller_that_opened_it(fake: Service) -> None:
    """The MCP library ties a session to the user that opened it, and the
    door makes each caller a user of its own."""
    door = Callers(fake.connect, offer, 60)
    app = transport.http_app(
        server.build_server([], lambda: fake.connect(ALICE)),
        path="/mcp",
        host="127.0.0.1",
        security=transport.transport_security("127.0.0.1", [], []),
        token=None,
        callers=door,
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
