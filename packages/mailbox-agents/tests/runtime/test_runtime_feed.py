"""The feed and the backfill over several passes: what a limit of the
service, a mail it cannot read, or a stop leaves is taken up where the
last pass ended."""

from __future__ import annotations

import asyncio
import contextlib
from collections.abc import Callable

import httpx
import pytest

from benethos_mailbox_agents.contract import (
    Action,
    ActionRequest,
    Context,
    Route,
    Trigger,
)
from benethos_mailbox_agents.errors import MailboxUnavailableError
from benethos_mailbox_agents.records import Event, MailMessage
from benethos_mailbox_agents.runtime.loop import Worker

from ..agents_fake import wire_message
from ..agents_helpers import Echo, Wired, settings, worker
from .loop_helpers import MATCH, ref, state_of


class Watcher(Echo):
    """Marks what is updated, and decides mail that has a keyword."""

    triggers = Trigger(
        routes={"message.updated": Route.OBSERVE, "message.created": Route.OBSERVE}
    )

    def __init__(self, **values: object) -> None:
        super().__init__(settings(stage="full", **values))
        self.seen: list[str] = []
        self.after: Callable[[], None] = lambda: None

    def select(self, event: Event) -> Route | None:
        return self.triggers.routes.get(event.type)

    async def observe(
        self, message: MailMessage, context: Context
    ) -> list[ActionRequest]:
        self.seen.append(message.ref.message_id)
        self.after()
        return [ActionRequest(Action.ADD_KEYWORD, message.ref, keyword=self.keyword)]

    def decide_again(self, message: MailMessage) -> bool:
        return "wanted" in message.keywords


def _limited(world: Wired, burst: int) -> list[float]:
    """The service refuses with 429 what goes beyond ``burst`` requests,
    until its caller waited. Answers the waits asked of the worker."""
    waits: list[float] = []
    left = burst

    def instead(request: httpx.Request) -> httpx.Response | None:
        nonlocal left
        left -= 1
        if left >= 0:
            return None
        return httpx.Response(
            429,
            headers={"Retry-After": "7"},
            json={"error": {"code": "rate_limited", "message": "x"}},
        )

    async def pause(seconds: float) -> None:
        nonlocal left
        waits.append(seconds)
        left = burst

    world.service.instead = instead
    world.mailbox.pause = pause
    return waits


def _updated(world: Wired, *ids: str) -> None:
    for message_id in ids:
        world.service.add(wire_message(message_id), "message.updated")


async def test_updates_beyond_the_limit_of_the_token_are_worked_through(
    world: Wired,
) -> None:
    agent = Watcher()
    run = worker(world, agent)
    await run.run_pass()
    ids = [f"m{i:02}" for i in range(40)]
    _updated(world, *ids)
    waits = _limited(world, 15)

    assert await run.run_pass() == 60

    assert agent.seen == ids
    assert world.store.cursor() == "40"
    assert waits and set(waits) == {7}


async def test_a_limit_that_never_ends_ends_the_pass(world: Wired) -> None:
    run = worker(world, Watcher())
    await run.run_pass()
    _updated(world, "m1")
    waits = _limited(world, 0)

    with pytest.raises(MailboxUnavailableError):
        await run.run_pass()

    assert len(waits) == 5


async def _passes(run: Worker, world: Wired, times: int) -> None:
    for _ in range(times):
        with contextlib.suppress(MailboxUnavailableError):
            await run.run_pass()
        world.clock.advance(hours=1)


async def test_two_updates_the_service_cannot_read_are_both_left(
    world: Wired,
) -> None:
    agent = Watcher(max_attempts=2)
    run = worker(world, agent)
    await run.run_pass()
    _updated(world, "m1", "bad1", "m2", "bad2", "m3")
    world.service.broken = {"bad1", "bad2"}

    await _passes(run, world, 4)

    assert agent.seen == ["m1", "m2", "m3"]
    assert world.store.cursor() == "5"


async def test_news_of_a_message_observed_already_is_observed(world: Wired) -> None:
    agent = Watcher(max_attempts=3)
    run = worker(world, agent)
    await run.run_pass()
    _updated(world, "m1", "bad")
    world.service.broken = {"bad"}
    await _passes(run, world, 1)
    assert agent.seen == ["m1"]

    world.service.change("message.updated", "m1")
    world.service.broken = set()
    await _passes(run, world, 1)

    assert agent.seen == ["m1", "m1", "bad"]
    assert world.store.cursor() == "3"


async def test_a_backfill_after_an_expired_feed_ends(world: Wired) -> None:
    """A limit, a mail refused and one that cannot be read: each is met
    once more or left, and none starts the backfill again for ever."""
    agent = Watcher(max_attempts=2)
    run = worker(world, agent)
    await run.run_pass()
    for i in range(30):
        world.service.add(
            wire_message(f"m{i:02}", subject="Your invoice", keywords=["wanted"]), None
        )
    world.service.broken = {"m03"}
    world.service.feed = [{}] * 7
    world.service.expired = {"0"}
    waits = _limited(world, 20)
    limit = world.service.instead
    assert limit is not None

    def refused(request: httpx.Request) -> httpx.Response | None:
        if request.url.path.endswith("/m05"):
            return httpx.Response(
                422, json={"error": {"code": "refused", "message": "x"}}
            )
        return limit(request)

    world.service.instead = refused
    world.fake_gateway.by_text = lambda text: MATCH

    await _passes(run, world, 4)

    assert world.store.cursor() == "7"
    assert waits
    kept = {f"m{i:02}" for i in range(30)} - {"m03", "m05"}
    assert {state_of(world, m) for m in kept} == {"done"}
    assert world.store.message(ref("m03")) is None
    assert world.store.message(ref("m05")) is None


async def test_a_long_backfill_writes_progress(world: Wired) -> None:
    """A mail a second, as an account over IMAP is paced: the health check
    must not see a loop that stands."""
    run = worker(world, Watcher())
    await run.run_pass()
    for i in range(400):
        world.service.add(wire_message(f"m{i:03}"), None)
    world.service.expired = {"0"}
    world.service.feed = [{}] * 3
    gaps: list[float] = []

    def instead(request: httpx.Request) -> None:
        world.clock.advance(seconds=1)
        last = world.store.progress()
        assert last is not None
        gaps.append((world.clock() - last).total_seconds())

    world.service.instead = instead

    await run.run_pass()

    assert len(gaps) > 400
    assert max(gaps) < 60


async def test_a_stop_ends_the_pass_after_the_message_it_is_at(world: Wired) -> None:
    agent = Watcher(poll_seconds=0.01)
    stop = asyncio.Event()
    await worker(world, agent).run_pass()
    _updated(world, "m1", "m2", "m3")
    agent.after = stop.set

    await asyncio.wait_for(worker(world, agent).run(stop), timeout=5)

    assert agent.seen == ["m1"]
    assert world.store.cursor() == "0"

    agent.after = lambda: None
    await worker(world, agent).run_pass()
    assert agent.seen == ["m1", "m1", "m2", "m3"]


async def test_a_stop_leaves_the_mail_behind_the_one_it_is_at(world: Wired) -> None:
    stop = asyncio.Event()
    for name in ("m1", "m2"):
        world.service.add(wire_message(name, subject="Your invoice"), None)
        world.store.enqueue(ref(name), world.clock())
    world.fake_gateway.answer(MATCH, MATCH)
    world.fake_gateway.during = stop.set

    await asyncio.wait_for(worker(world, poll_seconds=0.01).run(stop), timeout=5)

    assert (state_of(world, "m1"), state_of(world, "m2")) == ("done", "pending")


async def test_a_stop_ends_the_wait_for_a_limit(world: Wired) -> None:
    stop = asyncio.Event()
    run = worker(world, poll_seconds=0.01)
    await run.run_pass()

    def instead(request: httpx.Request) -> httpx.Response:
        stop.set()
        return httpx.Response(
            429,
            headers={"Retry-After": "60"},
            json={"error": {"code": "rate_limited", "message": "x"}},
        )

    world.service.instead = instead

    await asyncio.wait_for(run.run(stop), timeout=5)
