"""The part ahead: the due messages of an agent that decides a message
alone are decided at once, and finished one after the other in the order
of the queue."""

from __future__ import annotations

import asyncio
import json
import re
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import timedelta
from pathlib import Path

import httpx
import pytest

from benethos_mailbox_agents.contract import Context, Limits
from benethos_mailbox_agents.errors import (
    GatewayUnavailableError,
    MailboxUnavailableError,
    StateUnavailableError,
)
from benethos_mailbox_agents.llm.gateway import Gateway
from benethos_mailbox_agents.records import Decision, MailMessage
from benethos_mailbox_agents.runtime.ahead import decide_ahead, runs_ahead
from benethos_mailbox_agents.runtime.loop import Worker
from benethos_mailbox_agents.sources.mailbox import connect
from benethos_mailbox_agents.store import Store

from ..agents_fake import FakeGateway, FakeService, wire_message
from ..agents_helpers import Echo, Wired, settings, worker
from ..clocks import Clock
from .loop_helpers import MATCH, ref, state_of

# The pause of an answer, longer for the questions asked first, so the
# answers come back in another order than they were asked.
PAUSE = 0.002
REFUSED = {"label": "maybe", "quote": "x"}


class Late(FakeGateway):
    """Answers each question after a pause and counts how many are open
    at once. ``answered`` names the messages in the order answered. With
    ``gather`` set, the questions wait until that many arrived and are
    then answered in the reverse order, however far apart they came."""

    def __init__(self) -> None:
        super().__init__()
        self.open = 0
        self.most = 0
        self.arrived = 0
        self.gather = 0
        self.answered: list[str] = []
        self._held: list[asyncio.Event] = []
        self._releasing: asyncio.Task[None] | None = None

    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self.handle_late)

    async def handle_late(self, request: httpx.Request) -> httpx.Response:
        self.open += 1
        self.most = max(self.most, self.open)
        self.arrived += 1
        try:
            if self.gather:
                await self._held_back()
            else:
                await asyncio.sleep(PAUSE * (20 - self.arrived % 20))
        finally:
            self.open -= 1
        content = json.loads(request.content)["messages"][-1]["content"]
        found = re.search(r"\bm\d+\b", content)
        self.answered.append(found.group(0) if found else "")
        return self.handle(request)

    async def _held_back(self) -> None:
        go = asyncio.Event()
        self._held.append(go)
        if len(self._held) == self.gather:
            self._releasing = asyncio.create_task(self._release())
        # Questions that never come together fail the test, not hang it.
        async with asyncio.timeout(5):
            await go.wait()

    async def _release(self) -> None:
        """Let the held questions go, the last first, each once the one
        before was answered."""
        for go in reversed(self._held):
            answered = len(self.answered)
            go.set()
            while len(self.answered) == answered:
                await asyncio.sleep(0)


class Alone(Echo):
    """Echo, deciding each message alone: a message whose subject says
    ``rule`` is settled by its rules, without the model."""

    decides_alone = True

    async def decide(self, message: MailMessage, context: Context) -> Decision:
        if "rule" in (message.subject or ""):
            return Decision(label="match", source="baseline")
        return await super().decide(message, context)


class Few(Alone):
    """Alone, with three model calls a day."""

    limits = Limits(model_calls_per_message=1, model_calls_per_day=3)


@asynccontextmanager
async def _wired(tmp_path: Path) -> AsyncIterator[Wired]:
    """The fakes as ``wired`` makes them, with a gateway that answers late."""
    service, late = FakeService(), Late()
    async with (
        connect(
            "https://mailbox.example.test",
            "service-token",
            transport=service.transport(),
        ) as mailbox,
        Gateway(
            "https://gateway.example.test/v1",
            "gateway-key",
            "alias",
            timeout=120.0,
            transport=late.transport(),
        ) as gateway,
    ):
        with Store.open(tmp_path / "echo.db") as store:
            yield Wired(service, late, mailbox, gateway, store, Clock())


@pytest.fixture
async def late(tmp_path: Path) -> AsyncIterator[Wired]:
    async with _wired(tmp_path) as found:
        yield found


def _gateway(world: Wired) -> Late:
    assert isinstance(world.fake_gateway, Late)
    return world.fake_gateway


def _queue(world: Wired, *ids: str, rule: tuple[str, ...] = ()) -> None:
    """Mails in the inbox, due in the order given: one named in ``rule``
    is settled by the rules, every other asks the model."""
    for message_id in ids:
        subject = f"rule {message_id}" if message_id in rule else "Your invoice"
        world.service.add(
            wire_message(message_id, subject=f"{subject} {message_id}"), change=None
        )
        world.store.enqueue(ref(message_id), world.clock())
        world.clock.advance(seconds=1)


def _worker(world: Wired, agent: type[Echo] = Alone, at_once: int = 4) -> Worker:
    return worker(world, agent(settings(stage="full", model_calls_at_once=at_once)))


def _fetched(world: Wired, message_id: str) -> int:
    return sum(
        1
        for r in world.service.requests
        if r.method == "GET" and r.url.path.endswith(f"/messages/{message_id}")
    )


def _model_steps(world: Wired, message_id: str) -> int:
    return sum(1 for s in world.store.steps(ref(message_id)) if s.step == "model")


MAILS = tuple(f"m{n}" for n in range(1, 9))


async def test_four_at_once_are_open_at_the_same_time_never_more(
    late: Wired,
) -> None:
    _queue(late, *MAILS)
    late.fake_gateway.answer(*[MATCH] * 8)

    assert await _worker(late).process_due() == 8

    assert _gateway(late).most == 4
    assert [state_of(late, m) for m in MAILS] == ["done"] * 8


async def test_the_effects_keep_the_order_of_the_queue(late: Wired) -> None:
    ids = MAILS[:4]
    _queue(late, *ids)
    late.fake_gateway.answer(*[MATCH] * 4)
    _gateway(late).gather = 4

    await _worker(late).process_due()

    written = [path.rsplit("/", 1)[1] for path, _ in late.service.writes()]
    assert written == list(ids)
    assert _gateway(late).answered == list(reversed(ids))


async def test_the_daily_limit_holds_with_several_at_once(late: Wired) -> None:
    ids = MAILS[:6]
    _queue(late, *ids)
    late.fake_gateway.answer(*[MATCH] * 6)

    await _worker(late, Few).process_due()

    assert len(late.fake_gateway.requests) == 3
    assert sorted(state_of(late, m) for m in ids) == ["done"] * 3 + ["pending"] * 3
    tomorrow = late.clock() + timedelta(hours=12)
    for m in ids:
        row = late.store.message(ref(m))
        assert row is not None
        assert row.attempts == 0
        if row.state == "pending":
            assert row.next_attempt > tomorrow


async def test_a_gateway_away_holds_only_the_mail_that_needs_it(
    late: Wired,
) -> None:
    """No answer is queued: each question is answered 503. One more is
    asked after the first that failed, every later one fails without a
    request."""
    rules = ("m2", "m5")
    _queue(late, *MAILS, rule=rules)
    run = _worker(late, at_once=2)

    with pytest.raises(GatewayUnavailableError):
        await run.drain()

    # The third is under way or not when the second answer arrives.
    assert len(late.fake_gateway.requests) in (2, 3)
    for m in MAILS:
        row = late.store.message(ref(m))
        assert row is not None
        expected = ("done", 0) if m in rules else ("pending", 0)
        assert (row.state, row.attempts) == expected


async def test_a_refused_answer_counts_one_attempt_and_is_not_asked_again(
    late: Wired,
) -> None:
    ids = MAILS[:2]
    _queue(late, *ids)
    late.fake_gateway.answer(REFUSED, REFUSED)

    await _worker(late).process_due()

    assert len(late.fake_gateway.requests) == 2
    for m in ids:
        row = late.store.message(ref(m))
        assert row is not None
        assert (row.state, row.attempts) == ("pending", 1)
        assert _model_steps(late, m) == 1


async def test_a_service_away_ends_the_pass_and_nothing_is_asked_twice(
    late: Wired,
) -> None:
    ids = MAILS[:6]
    _queue(late, *ids)
    late.fake_gateway.answer(*[MATCH] * 6)
    late.service.broken = {"m3"}
    run = _worker(late)

    with pytest.raises(MailboxUnavailableError):
        await run.process_due()

    assert (state_of(late, "m1"), state_of(late, "m2")) == ("done", "done")
    assert [state_of(late, m) for m in ids[2:]] == ["pending"] * 4
    late.service.broken = set()
    await run.process_due()

    assert [state_of(late, m) for m in ids] == ["done"] * 6
    assert len(late.fake_gateway.requests) == 6
    assert all(_model_steps(late, m) == 1 for m in ids)


async def test_a_state_away_during_the_part_ahead_is_waited_for(
    late: Wired, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Progress written ahead meets the same error as the message's turn:
    the pass ends with it as an upstream away, not with a group of them."""
    _queue(late, *MAILS[:4])
    late.fake_gateway.answer(*[MATCH] * 4)

    def away(at: object) -> None:
        raise StateUnavailableError(1, "AdminShutdown (57P01)")

    monkeypatch.setattr(late.store, "set_progress", away)

    with pytest.raises(StateUnavailableError):
        await _worker(late).process_due()


async def test_an_agent_that_does_not_decide_alone_runs_one_at_a_time(
    late: Wired,
) -> None:
    _queue(late, *MAILS[:4])
    late.fake_gateway.answer(*[MATCH] * 4)

    await _worker(late, Echo).process_due()

    assert _gateway(late).most == 1
    assert [state_of(late, m) for m in MAILS[:4]] == ["done"] * 4


async def test_a_message_the_rules_settle_is_not_fetched_anew(late: Wired) -> None:
    """The steps read the message the rules settle once, the one the model
    decides once more before its effect, as one at a time. The executor
    reads each again before it writes."""
    _queue(late, "m1", "m2", rule=("m1",))
    late.fake_gateway.answer(MATCH)

    await _worker(late).process_due()

    assert (state_of(late, "m1"), state_of(late, "m2")) == ("done", "done")
    assert (_fetched(late, "m1"), _fetched(late, "m2")) == (1 + 1, 2 + 1)


async def test_at_one_nothing_runs_ahead(late: Wired) -> None:
    _queue(late, *MAILS[:4])
    late.fake_gateway.answer(*[MATCH] * 4)
    run = _worker(late, at_once=1)

    assert not runs_ahead(run.runner)
    rows = late.store.due(late.clock(), 50)
    assert (
        await decide_ahead(
            run.runner,
            rows,
            late.store,
            late.clock,
            skips=lambda ref: False,
            met=lambda ref, error: None,
        )
        == {}
    )
    await run.process_due()

    assert _gateway(late).most == 1
    assert [state_of(late, m) for m in MAILS[:4]] == ["done"] * 4


async def test_a_stop_begins_no_further_message(
    late: Wired, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Told to stop at the first answer, the worker ends with the messages
    under way: the time it has for a stop is that of one model call."""
    ids = tuple(f"m{n}" for n in range(10, 20))
    _queue(late, *ids)
    late.fake_gateway.answer(*[MATCH] * 10)
    stop, handle = asyncio.Event(), late.fake_gateway.handle

    def last(request: httpx.Request) -> httpx.Response:
        stop.set()
        return handle(request)

    monkeypatch.setattr(late.fake_gateway, "handle", last)

    async with asyncio.timeout(5):
        await _worker(late).run(stop)

    assert 1 <= len(late.fake_gateway.requests) <= 4
