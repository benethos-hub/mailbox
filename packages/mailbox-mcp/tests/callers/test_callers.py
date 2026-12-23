"""The callers of a server in pass-through: found by the digest of their
token, asked at ``/v1/me``, refused tokens remembered, the longest idle
forgotten beyond the bounds."""

from __future__ import annotations

import dataclasses
import logging

import anyio
import pytest

from benethos_mailbox_common.values import secret
from benethos_mailbox_mcp.callers import BusyError, Caller, Callers, TokenRefusedError
from benethos_mailbox_mcp.callers import caller as caller_module
from benethos_mailbox_mcp.callers import store as store_module
from benethos_mailbox_mcp.errors import ApiError, ServiceUnavailableError
from benethos_mailbox_mcp.serving.instance import Instance

from ..callers_helpers import ALICE, BOB, Service
from ..clocks import Seconds


def offer(operations: set[str] | None) -> tuple[str, ...]:
    if operations is None:
        return ("server_status",)
    return ("server_status", *sorted(operations))


@pytest.fixture
def service() -> Service:
    return Service()


@pytest.fixture
def clock() -> Seconds:
    return Seconds()


@pytest.fixture
def store(service: Service, clock: Seconds) -> Callers:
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
    store: Callers, clock: Seconds, service: Service
) -> None:
    caller = await store.ask(ALICE)
    clock.now += 59
    assert store.known(ALICE) is caller
    clock.now += 1
    assert store.known(ALICE) is None
    assert await store.ask(ALICE) is caller
    assert service.asked == {ALICE: 2}


async def test_a_refused_token_is_answered_without_asking(
    store: Callers, clock: Seconds, service: Service
) -> None:
    with pytest.raises(TokenRefusedError):
        await store.ask("a-wrong-token")
    assert store.refused("a-wrong-token")
    clock.now += store_module.REFUSED_FOR - 1
    assert store.refused("a-wrong-token")
    clock.now += 1
    assert not store.refused("a-wrong-token")
    assert service.asked == {"a-wrong-token": 1}
    assert service.closed == 1
    assert len(store) == 0


async def test_a_token_refused_later_forgets_its_caller(
    store: Callers, clock: Seconds, service: Service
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


async def test_server_status_names_every_tool_a_caller_is_offered(
    store: Callers, service: Service
) -> None:
    """Itself among them, for a caller with rights and one without."""
    service.answers[BOB] = (403, {"error": {"code": "forbidden", "message": "no"}})
    for token in (ALICE, BOB):
        caller = await store.ask(token)
        assert "server_status" in caller.shown
        assert Instance().report(caller).offered == caller.shown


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
    store: Callers, clock: Seconds, service: Service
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
        await anyio.wait_all_tasks_blocked()
        service.gate.set()
    assert service.asked == {ALICE: 1}
    assert found[0] is found[1]


async def test_two_at_once_with_a_wrong_token_ask_once(
    store: Callers, service: Service
) -> None:
    """The one waiting finds the token refused and does not ask again,
    which would count a second failure against this server's address."""
    service.gate = anyio.Event()
    refused: list[str] = []

    async def ask() -> None:
        try:
            await store.ask("a-wrong-token")
        except TokenRefusedError:
            refused.append("a-wrong-token")

    async with anyio.create_task_group() as tasks:
        tasks.start_soon(ask)
        tasks.start_soon(ask)
        await anyio.wait_all_tasks_blocked()
        service.gate.set()
    assert len(refused) == 2
    assert service.asked == {"a-wrong-token": 1}


async def test_no_more_than_a_few_tokens_are_asked_for_at_once(
    store: Callers, service: Service
) -> None:
    service.gate = anyio.Event()
    busy: list[str] = []
    refused: list[str] = []

    async def ask(token: str) -> None:
        try:
            await store.ask(token)
        except BusyError:
            busy.append(token)
        except TokenRefusedError:
            refused.append(token)

    async with anyio.create_task_group() as tasks:
        for number in range(store_module.AT_ONCE + 2):
            tasks.start_soon(ask, f"token-{number}")
        await anyio.wait_all_tasks_blocked()
        service.gate.set()
    assert len(busy) == 2
    assert len(service.asked) == store_module.AT_ONCE
    assert len(refused) == store_module.AT_ONCE


async def test_a_flood_of_strangers_shuts_no_known_caller_out(
    store: Callers, service: Service, clock: Seconds
) -> None:
    alice = await store.ask(ALICE)
    clock.now += 60
    service.gate = anyio.Event()
    service.ungated = {ALICE}
    busy: list[str] = []

    async def stranger(token: str) -> None:
        try:
            await store.ask(token)
        except (BusyError, TokenRefusedError):
            busy.append(token)

    async with anyio.create_task_group() as tasks:
        for number in range(store_module.AT_ONCE):
            tasks.start_soon(stranger, f"token-{number}")
        await anyio.wait_all_tasks_blocked()
        with pytest.raises(BusyError):
            await store.ask("one-stranger-more")
        assert await store.ask(ALICE) is alice
        assert service.asked[ALICE] == 2
        service.gate.set()


async def test_the_bound_forgets_the_idlest_and_closes_its_client(
    service: Service, clock: Seconds, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(store_module, "MOST_CALLERS", 2)
    store = Callers(service.connect, offer, 60, clock=clock)
    service.answers["token-of-carol"] = service.answers[ALICE]
    await store.ask(ALICE)
    await store.ask(BOB)
    assert store.known(ALICE) is not None
    await store.ask("token-of-carol")
    assert store.known(BOB) is None
    assert store.known(ALICE) is not None
    assert service.closed == 1


async def test_a_caller_asked_again_is_no_longer_the_idlest(
    service: Service, clock: Seconds, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(store_module, "MOST_CALLERS", 2)
    store = Callers(service.connect, offer, 60, clock=clock)
    service.answers["token-of-carol"] = service.answers[ALICE]
    await store.ask(ALICE)
    await store.ask(BOB)
    clock.now += 60
    await store.ask(ALICE)
    await store.ask("token-of-carol")
    assert store.known(BOB) is None
    assert store.known(ALICE) is not None
    assert service.closed == 1


async def test_callers_idle_an_hour_are_forgotten(
    store: Callers, service: Service, clock: Seconds
) -> None:
    for name in ("carol", "dave"):
        service.answers[f"token-of-{name}"] = service.answers[ALICE]
    for token in (ALICE, BOB, "token-of-carol"):
        await store.ask(token)
    clock.now += store_module.IDLE - 1
    await store.ask("token-of-dave")
    assert len(store) == 4
    clock.now += 1
    service.answers["token-of-erin"] = service.answers[ALICE]
    await store.ask("token-of-erin")
    assert len(store) == 2
    assert service.closed == 3


async def test_a_caller_at_work_is_not_idle_however_long_its_rights_hold(
    service: Service, clock: Seconds
) -> None:
    """With an interval over ``IDLE`` it is asked for less often than it
    would be forgotten."""
    store = Callers(service.connect, offer, 2 * store_module.IDLE, clock=clock)
    alice = await store.ask(ALICE)
    for _ in range(61):
        clock.now += 60
        assert store.known(ALICE) is alice
    await store.ask(BOB)
    assert store.known(ALICE) is alice and alice.client is not None


async def test_a_caller_with_an_open_request_is_not_idle(
    store: Callers, service: Service, clock: Seconds
) -> None:
    """Such as the stream of its session, which runs no request of the
    protocol. From its end it is idle."""
    alice = await store.ask(ALICE)
    with store.holding(alice):
        clock.now += store_module.IDLE + 1
        await store.ask(BOB)
        assert (len(store), service.closed) == (2, 0)
        clock.now += store_module.IDLE + 1
    for name in ("carol", "dave"):
        service.answers[f"token-of-{name}"] = service.answers[ALICE]
    await store.ask("token-of-carol")
    assert (len(store), service.closed) == (2, 1)
    clock.now += store_module.IDLE
    await store.ask("token-of-dave")
    assert (len(store), service.closed) == (1, 3)


async def test_a_caller_asked_for_now_is_not_forgotten(
    store: Callers,
    service: Service,
    clock: Seconds,
) -> None:
    """Its rights are asked for again while a stranger comes in: the
    caller the ask answers is still kept, with its client."""
    await store.ask(ALICE)
    clock.now += store_module.IDLE
    service.gate, service.ungated = anyio.Event(), {BOB}
    found: list[Caller] = []

    async def again() -> None:
        found.append(await store.ask(ALICE))

    async with anyio.create_task_group() as tasks:
        tasks.start_soon(again)
        await anyio.wait_all_tasks_blocked()
        await store.ask(BOB)
        service.gate.set()
    assert store.known(ALICE) is found[0]
    assert found[0].client is not None


async def test_a_full_store_of_callers_at_work_still_answers_the_one_it_asks(
    store: Callers,
    service: Service,
    clock: Seconds,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """With no caller idle and room for one alone, the one asked for makes
    room for the stranger. Its request is served all the same, and the next
    one asks again."""
    monkeypatch.setattr(store_module, "MOST_CALLERS", 1)
    await store.ask(ALICE)
    clock.now += store_module.IDLE
    service.gate, service.ungated = anyio.Event(), {BOB}
    found: list[Caller] = []

    async def again() -> None:
        found.append(await store.ask(ALICE))

    async with anyio.create_task_group() as tasks:
        tasks.start_soon(again)
        await anyio.wait_all_tasks_blocked()
        await store.ask(BOB)
        service.gate.set()
    assert len(found) == 1
    assert store.known(ALICE) is None and store.known(BOB) is not None


async def test_a_caller_served_now_is_kept_at_the_bound(
    service: Service, clock: Seconds, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(store_module, "MOST_CALLERS", 2)
    store = Callers(service.connect, offer, 60, clock=clock)
    service.answers["token-of-carol"] = service.answers[ALICE]
    alice = await store.ask(ALICE)
    with caller_module.serving(alice):
        await store.ask(BOB)
        await store.ask("token-of-carol")
        assert alice.client is not None
        assert store.known(ALICE) is alice
    assert store.known(BOB) is None
    assert service.closed == 1


async def test_a_refusal_found_after_a_missing_right_is_kept_quiet(
    store: Callers, service: Service, clock: Seconds
) -> None:
    """Asked again after a tool lacked a right, the service refuses the
    token: the caller is forgotten and the tool's own error stands."""
    bob = await store.ask(BOB)
    del service.answers[BOB]
    clock.now += store_module.SOON
    await store.after(bob, ApiError(403, "forbidden", "no"))
    assert store.refused(BOB)
    assert store.known(BOB) is None
    assert service.closed == 1


async def test_the_refused_are_bounded(
    store: Callers, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(store_module, "MOST_REFUSED", 2)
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
    store: Callers, clock: Seconds, service: Service
) -> None:
    changed: list[tuple[str, ...]] = []

    async def told(caller: Caller, before: tuple[str, ...]) -> None:
        changed.append(before)

    store = Callers(service.connect, offer, 60, told, clock=clock)
    caller = await store.ask(BOB)
    missing = ApiError(403, "forbidden", "no share")
    await store.after(caller, missing)
    assert service.asked == {BOB: 1}
    clock.now += store_module.SOON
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
    # A server_status still running for it says so.
    assert caller.token_valid == "no"
    assert Instance().report(caller).seen.token_valid == "no"
    assert store.known(ALICE) is None
    assert store.refused(ALICE)
    assert service.closed == 1


async def test_a_refused_token_is_a_warning_without_the_token(
    store: Callers, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.WARNING), pytest.raises(TokenRefusedError):
        await store.ask("a-wrong-token")
    assert caplog.messages == ["the service refused a token (HTTP 401)"]
