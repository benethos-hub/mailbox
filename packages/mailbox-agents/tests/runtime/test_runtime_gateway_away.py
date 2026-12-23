"""A gateway that is away, told from one that fails for one mail alone,
and the mail that needs no model while others wait for it."""

from __future__ import annotations

from datetime import datetime
from typing import Any

import httpx
import pytest

from benethos_mailbox_agents.contract import (
    Action,
    ActionRequest,
    Context,
    Route,
    Trigger,
)
from benethos_mailbox_agents.records import Decision, MailMessage
from benethos_mailbox_agents.store import MessageRow

from ..agents_fake import ACCOUNT, wire_message
from ..agents_helpers import Echo, Wired, settings, worker
from .loop_helpers import MATCH, ref, state_of


def _queue(world: Wired, *ids: str, subject: str = "Your invoice") -> None:
    for message_id in ids:
        world.service.add(
            wire_message(message_id, subject=f"{subject} {message_id}"), None
        )
        world.store.enqueue(ref(message_id), world.clock())


def _attempts(world: Wired, message_id: str) -> int:
    row = world.store.message(ref(message_id))
    assert row is not None
    return row.attempts


def _times_out_on(*named: str) -> Any:
    def by_text(text: str) -> dict[str, Any]:
        if any(name in text for name in named):
            raise httpx.ReadTimeout("too slow")
        return MATCH

    return by_text


@pytest.mark.parametrize("at_once", [1, 3])
async def test_a_mail_the_gateway_never_answers_ends_and_holds_nothing_up(
    world: Wired, at_once: int
) -> None:
    run = worker(world, max_attempts=2, model_calls_at_once=at_once)
    await run.run_pass()
    world.fake_gateway.by_text = _times_out_on("slow")
    _queue(world, "slow", "m1", "m2")

    assert await run.run_pass() == 60
    assert (state_of(world, "m1"), state_of(world, "m2")) == ("done", "done")
    assert _attempts(world, "slow") == 1

    # Alone it says nothing of the gateway, with the next mail it does.
    world.clock.advance(hours=2)
    await run.run_pass()
    assert _attempts(world, "slow") == 1
    _queue(world, "m3")
    world.clock.advance(hours=2)
    await run.run_pass()

    assert state_of(world, "m3") == "done"
    assert state_of(world, "slow") == "failed"


async def test_a_gateway_that_fails_for_all_counts_no_attempt(world: Wired) -> None:
    run = worker(world, max_attempts=2)
    await run.run_pass()
    _queue(world, "m1", "m2", "m3")

    for _ in range(6):
        await run.run_pass()
        world.clock.advance(hours=2)

    assert [_attempts(world, m) for m in ("m1", "m2", "m3")] == [0, 0, 0]
    waiting = world.store.waiting()
    assert waiting is not None and waiting.code == "gateway_unavailable"


async def test_two_mails_it_never_answers_do_not_pass_for_an_outage(
    world: Wired,
) -> None:
    run = worker(world, max_attempts=2)
    await run.run_pass()
    world.fake_gateway.by_text = _times_out_on("slow")
    _queue(world, "slow1", "slow2", "m1", "m2")

    for _ in range(4):
        await run.run_pass()
        world.clock.advance(hours=2)
        _queue(world, f"later{_}")

    assert (state_of(world, "m1"), state_of(world, "m2")) == ("done", "done")
    assert state_of(world, "slow1") == state_of(world, "slow2") == "failed"


class Ruled(Echo):
    """Settles a mail its rules know, and ticks."""

    triggers = Trigger(routes={"message.created": Route.DECIDE}, tick=True)
    ticked = 0

    async def decide(self, message: MailMessage, context: Context) -> Decision:
        if "rule" in (message.subject or ""):
            return Decision(label="match", source="baseline")
        return await super().decide(message, context)

    async def tick(self, now: object, context: Context) -> list[ActionRequest]:
        type(self).ticked += 1
        return [ActionRequest(Action.ADD_KEYWORD, ref("due"), keyword=self.keyword)]


@pytest.mark.parametrize(("waiting", "passes"), [(50, 1), (120, 3)])
async def test_waiting_mail_holds_up_no_other_mail_and_no_tick(
    world: Wired, waiting: int, passes: int
) -> None:
    """A pass fetches 50 at most, and none again that waits already."""
    Ruled.ticked = 0
    world.service.add(wire_message("due"), None)
    run = worker(world, Ruled(settings(stage="full", tick_seconds=1)))
    _queue(world, *(f"w{i:03}" for i in range(waiting)))
    for _ in range(passes):
        await run.run_pass()
        world.clock.advance(hours=2)
    asked = len(world.fake_gateway.requests)
    _queue(world, "ruled", subject="By a rule")

    await run.run_pass()

    assert state_of(world, "ruled") == "done"
    assert world.service.messages[(ACCOUNT, "due")]["keywords"] == ["echo"]
    # The gateway is asked twice a pass, however many wait for it.
    assert (asked, len(world.fake_gateway.requests)) == (2 * passes, 2 * passes + 2)
    assert world.store.counts()["pending"] == waiting
    assert {_attempts(world, f"w{i:03}") for i in range(waiting)} == {0}


async def test_nothing_is_held_against_a_mail_that_ended_at_its_fetch(
    world: Wired,
) -> None:
    """It waited for the gateway once, and what was noted of it then went
    only with a mail that goes through."""
    run = worker(world, max_attempts=1)
    await run.run_pass()
    _queue(world, "m1")
    await run.run_pass()
    assert run._held == {ref("m1")} == run.runner.watch.suspected

    world.clock.advance(hours=2)
    world.service.instead = lambda request: (
        httpx.Response(503) if "/messages/m1" in request.url.path else None
    )
    await run.run_pass()

    assert state_of(world, "m1") == "failed"
    assert run._held == set() == run.runner.watch.suspected


async def test_a_pass_reads_each_waiting_mail_a_few_times_at_most(
    world: Wired, monkeypatch: pytest.MonkeyPatch
) -> None:
    """However many wait for the gateway, and in their order."""
    run = worker(world)
    await run.run_pass()
    waiting = [f"w{i:04}" for i in range(1000)]
    _queue(world, *waiting)
    run._held = {ref(name) for name in waiting}
    read: list[int] = []
    due = world.store.due

    def counted(now: datetime, limit: int) -> list[MessageRow]:
        found = due(now, limit)
        read.append(len(found))
        return found

    monkeypatch.setattr(world.store, "due", counted)
    await run.run_pass()

    assert run._waiting == run._held
    assert sum(read) < 6 * len(waiting)
