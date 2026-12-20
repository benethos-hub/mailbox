"""A run holds one state of the settings from its start to its end
(concept 7.10): a request of the API, a round of a background loop. A
setting changed while it runs reaches the next run, never the one in
progress. Through the app and the services the assembly builds."""

from __future__ import annotations

from typing import NoReturn

import anyio
import pytest
from fastapi.testclient import TestClient

from benethos_mailbox_service.assembly import Services, build_services, create_app
from benethos_mailbox_service.config import Settings
from benethos_mailbox_service.domain.activity import HOST, SERVICE
from benethos_mailbox_service.domain.rounds import each_round_in, rounds

from ..clocks import Clock
from ..conftest import CHEAP


@pytest.fixture
def built(clock: Clock) -> Services:
    return build_services(
        Settings(storage="memory", sync_interval=0), password_hasher=CHEAP, clock=clock
    )


def test_a_request_sees_one_state_the_next_one_the_new(
    built: Services, clock: Clock
) -> None:
    live = built.settings.live
    seen: list[tuple[bool, list[str]]] = []

    def probe() -> dict[str, bool]:
        before = live.current()
        # Changed elsewhere while the request runs, and the seconds passed.
        live.set("connect_loopback", True, HOST)
        live.set("connect_redirect_hosts", ["app.example.org"], HOST)
        clock.tick(seconds=10)
        after = live.current()
        seen.append((before.connect_loopback, before.connect_redirect_hosts))
        seen.append((after.connect_loopback, after.connect_redirect_hosts))
        return {"loopback": after.connect_loopback}

    app = create_app(built.settings.live.start, built)
    app.add_api_route("/v1/probe", probe)
    client = TestClient(app)
    assert client.get("/v1/probe").json() == {"loopback": False}
    assert seen[0] == seen[1]
    assert seen[0][0] is False
    assert client.get("/v1/probe").json() == {"loopback": True}
    assert seen[2][1] == ["app.example.org"]


class _StopError(Exception):
    pass


async def test_a_round_and_its_pause_see_one_state(
    built: Services, clock: Clock
) -> None:
    live = built.settings.live
    seen: list[bool] = []

    async def one() -> None:
        seen.append(live.current().connect_loopback)
        live.set("connect_loopback", not live.current().connect_loopback, HOST)
        clock.tick(seconds=10)

    async def sleep(_: float) -> None:
        # The pause belongs to the round.
        seen.append(live.current().connect_loopback)
        if len(seen) == 4:
            raise _StopError

    async def loop() -> NoReturn:
        await rounds(one, pause=1, sleep=sleep, activity=built.activity, by=SERVICE)

    with each_round_in(live.run), pytest.raises(_StopError):
        await loop()
    assert seen == [False, False, True, True]


def test_outside_a_run_the_newest_state_answers(built: Services, clock: Clock) -> None:
    live = built.settings.live
    live.set("connect_loopback", True, HOST)
    assert live.current().connect_loopback is True
    with live.run() as held:
        live.set("connect_loopback", False, HOST)
        clock.tick(seconds=10)
        assert live.current() is held.settings
        assert live.latest().settings.connect_loopback is False


async def test_a_worker_thread_sees_the_state_of_its_round(
    built: Services, clock: Clock
) -> None:
    """The guard of an IMAP account reads its pace in a worker thread:
    anyio hands the thread the context of the round that started it."""
    live = built.settings.live
    seen: list[int] = []

    def in_thread() -> None:
        seen.append(live.current().imap_burst)

    async def one() -> None:
        live.set("imap_burst", 3, HOST)
        clock.tick(seconds=10)
        await anyio.to_thread.run_sync(in_thread)

    async def sleep(seconds: float) -> None:
        raise _StopError

    with each_round_in(live.run), pytest.raises(_StopError):
        await rounds(one, pause=60.0, sleep=sleep, activity=built.activity, by=SERVICE)
    # Outside a run a thread gets the newest state.
    await anyio.to_thread.run_sync(in_thread)
    assert seen == [10, 3]
