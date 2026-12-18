"""The callers of a server in pass-through: found by the digest of their
token, asked at ``/v1/me``, refused tokens remembered, the longest idle
forgotten beyond the bounds."""

from __future__ import annotations

import dataclasses
from typing import Any

import anyio
import httpx
import pytest

from benethos_mailbox_client import MailboxClient
from benethos_mailbox_common.values import secret
from benethos_mailbox_mcp import callers
from benethos_mailbox_mcp.callers import (
    BusyError,
    Caller,
    Callers,
    TokenRefusedError,
)
from benethos_mailbox_mcp.errors import ApiError, ServiceUnavailableError

from .rights_helpers import ME, me_with

ALICE = "token-of-alice"  # pragma: allowlist secret
BOB = "token-of-bob"  # pragma: allowlist secret


class Service:
    """``/v1/me`` per token: an answer, a status, or no answer while
    ``down``. Counts the requests per token and the clients closed."""

    def __init__(self) -> None:
        self.answers: dict[str, tuple[int, dict[str, Any]]] = {
            ALICE: (200, {**ME, "user_id": "usr_alice"}),
            BOB: (200, {**me_with("share_attachment"), "user_id": "usr_bob"}),
        }
        self.asked: dict[str, int] = {}
        self.down = False
        self.closed = 0
        self.gate: anyio.Event | None = None

    async def __call__(self, request: httpx.Request) -> httpx.Response:
        token = request.headers["authorization"].removeprefix("Bearer ")
        self.asked[token] = self.asked.get(token, 0) + 1
        if self.gate is not None:
            await self.gate.wait()
        if self.down:
            raise httpx.ConnectError("refused", request=request)
        status, body = self.answers.get(
            token, (401, {"error": {"code": "unauthorized", "message": "no"}})
        )
        headers = {"Retry-After": "7"} if status == 429 else {}
        return httpx.Response(status, json=body, headers=headers)

    def connect(self, token: str) -> MailboxClient:
        service = self

        class Counted(MailboxClient):
            async def aclose(self) -> None:
                service.closed += 1
                await super().aclose()

        return Counted("https://mail.test", token, transport=httpx.MockTransport(self))


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def offer(operations: set[str] | None) -> tuple[str, ...]:
    if operations is None:
        return ("server_status",)
    return ("server_status", *sorted(operations))


@pytest.fixture
def service() -> Service:
    return Service()


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def store(service: Service, clock: Clock) -> Callers:
    return Callers(service.connect, offer, 60, clock=clock)


async def test_an_answer_stores_the_caller(store: Callers, service: Service) -> None:
    assert store.known(ALICE) is None
    caller = await store.ask(ALICE)
    assert caller.user_id == "usr_alice"
    assert caller.token_valid == "yes"
    assert "get_message" in caller.shown
    assert store.known(ALICE) is caller
    assert service.asked == {ALICE: 1}


async def test_two_tokens_are_two_callers(store: Callers) -> None:
    alice, bob = await store.ask(ALICE), await store.ask(BOB)
    assert alice is not bob
    assert alice.id != bob.id
    assert "share_attachment" in bob.shown
    assert "share_attachment" not in alice.shown


async def test_the_rights_hold_for_their_interval(
    store: Callers, clock: Clock, service: Service
) -> None:
    caller = await store.ask(ALICE)
    clock.now += 59
    assert store.known(ALICE) is caller
    clock.now += 1
    assert store.known(ALICE) is None
    assert await store.ask(ALICE) is caller
    assert service.asked == {ALICE: 2}


async def test_a_refused_token_is_answered_without_asking(
    store: Callers, clock: Clock, service: Service
) -> None:
    with pytest.raises(TokenRefusedError):
        await store.ask("a-wrong-token")
    assert store.refused("a-wrong-token")
    clock.now += callers.REFUSED_FOR - 1
    assert store.refused("a-wrong-token")
    clock.now += 1
    assert not store.refused("a-wrong-token")
    assert service.asked == {"a-wrong-token": 1}
    assert service.closed == 1
    assert len(store) == 0


async def test_a_token_refused_later_forgets_its_caller(
    store: Callers, clock: Clock, service: Service
) -> None:
    await store.ask(ALICE)
    del service.answers[ALICE]
    clock.now += 60
    with pytest.raises(TokenRefusedError):
        await store.ask(ALICE)
    assert store.known(ALICE) is None
    assert store.refused(ALICE)
    assert service.closed == 1


async def test_a_403_keeps_the_tools_offered_always(
    store: Callers, service: Service
) -> None:
    service.answers[ALICE] = (403, {"error": {"code": "forbidden", "message": "no"}})
    caller = await store.ask(ALICE)
    assert caller.shown == ("server_status",)
    assert store.known(ALICE) is caller


@pytest.mark.parametrize("down", [True, False])
async def test_a_service_in_trouble_lets_no_new_caller_in(
    store: Callers, service: Service, down: bool
) -> None:
    if down:
        service.down = True
    else:
        limited = {"error": {"code": "rate_limited", "message": "slow down"}}
        service.answers[ALICE] = (429, limited)
    with pytest.raises((ServiceUnavailableError, ApiError)) as caught:
        await store.ask(ALICE)
    if not down:
        assert isinstance(caught.value, ApiError)
        assert caught.value.retry_after == 7
    assert len(store) == 0
    assert not store.refused(ALICE)
    assert service.closed == 1


async def test_a_known_caller_keeps_its_tools_while_the_service_is_away(
    store: Callers, clock: Clock, service: Service
) -> None:
    caller = await store.ask(ALICE)
    shown = caller.shown
    service.down = True
    clock.now += 60
    assert await store.ask(ALICE) is caller
    assert caller.shown == shown
    assert store.known(ALICE) is caller


async def test_two_at_once_ask_once(store: Callers, service: Service) -> None:
    service.gate = anyio.Event()
    found: list[Caller] = []

    async def ask() -> None:
        found.append(await store.ask(ALICE))

    async with anyio.create_task_group() as tasks:
        tasks.start_soon(ask)
        tasks.start_soon(ask)
        await anyio.sleep(0.05)
        service.gate.set()
    assert service.asked == {ALICE: 1}
    assert found[0] is found[1]


async def test_no_more_than_a_few_tokens_are_asked_for_at_once(
    store: Callers, service: Service
) -> None:
    service.gate = anyio.Event()
    busy: list[str] = []

    async def ask(token: str) -> None:
        try:
            await store.ask(token)
        except BusyError:
            busy.append(token)
        except TokenRefusedError:
            pass

    async with anyio.create_task_group() as tasks:
        for number in range(callers.AT_ONCE + 2):
            tasks.start_soon(ask, f"token-{number}")
        await anyio.sleep(0.05)
        service.gate.set()
    assert len(busy) == 2
    assert len(service.asked) == callers.AT_ONCE


async def test_the_bound_forgets_the_idlest_and_closes_its_client(
    service: Service, clock: Clock, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(callers, "MOST_CALLERS", 2)
    store = Callers(service.connect, offer, 60, clock=clock)
    service.answers["token-of-carol"] = service.answers[ALICE]
    await store.ask(ALICE)
    await store.ask(BOB)
    assert store.known(ALICE) is not None
    await store.ask("token-of-carol")
    assert store.known(BOB) is None
    assert store.known(ALICE) is not None
    assert service.closed == 1


async def test_the_refused_are_bounded(
    store: Callers, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(callers, "MOST_REFUSED", 2)
    for token in ("wrong-1", "wrong-2", "wrong-3"):
        with pytest.raises(TokenRefusedError):
            await store.ask(token)
    assert not store.refused("wrong-1")
    assert store.refused("wrong-3")


async def test_the_end_closes_every_client(store: Callers, service: Service) -> None:
    await store.ask(ALICE)
    await store.ask(BOB)
    await store.aclose()
    assert service.closed == 2
    assert len(store) == 0


async def test_a_caller_holds_no_token(store: Callers) -> None:
    """The token is in the client's headers alone, and the store finds a
    caller by its digest, never by the token."""
    caller = await store.ask(ALICE)
    for each in dataclasses.fields(caller):
        if each.name == "client":
            continue
        value = repr(getattr(caller, each.name))
        assert ALICE not in value
        assert secret.digest(ALICE) not in value
    assert ALICE not in repr(store.__dict__)


async def test_a_tool_refused_for_a_missing_right_asks_again(
    store: Callers, clock: Clock, service: Service
) -> None:
    changed: list[tuple[str, ...]] = []

    async def told(caller: Caller, before: tuple[str, ...]) -> None:
        changed.append(before)

    store = Callers(service.connect, offer, 60, told, clock=clock)
    caller = await store.ask(BOB)
    missing = ApiError(403, "forbidden", "no share")
    await store.after(caller, missing)
    assert service.asked == {BOB: 1}
    clock.now += callers.SOON
    service.answers[BOB] = service.answers[ALICE]
    await store.after(caller, missing)
    assert service.asked == {BOB: 2}
    assert "share_attachment" not in caller.shown
    assert len(changed) == 1


async def test_a_tool_refused_for_the_token_forgets_the_caller(
    store: Callers, service: Service
) -> None:
    caller = await store.ask(ALICE)
    await store.after(caller, ApiError(401, "unauthorized", "no"))
    assert store.known(ALICE) is None
    assert store.refused(ALICE)
    assert service.closed == 1
