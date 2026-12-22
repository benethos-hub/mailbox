"""Who is to blame for a failure: a quiet account whose folders answer
without its server, a mail that once met its account away, and one target
of a hand-over beside another that answers."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest

from benethos_mailbox_agents.agents.handover.agent import Handover
from benethos_mailbox_agents.errors import GatewayUnavailableError
from benethos_mailbox_agents.llm.gateway import Handed
from benethos_mailbox_agents.runtime import loop
from benethos_mailbox_agents.runtime.handovers import Handing
from benethos_mailbox_agents.runtime.loop import Worker
from benethos_mailbox_agents.store import MessageRow

from ..agents_fake import wire_message
from ..agents_helpers import Wired, settings, wired, worker
from .accounts_helpers import arrives, fails, state
from .handovers_helpers import Told


async def test_one_mail_of_an_account_whose_folders_answer_waits(two: Wired) -> None:
    """For POP3 the service names the folders without asking the server,
    so they say nothing of an account that is down."""
    run = worker(two, max_attempts=2)
    await run.run_pass()
    arrives(two, "only")
    two.service.instead = fails("/accounts/acc2/messages")

    for _ in range(6):
        assert await run.run_pass() == 60
        two.clock.advance(hours=2)

    assert state(two, "only") == ("pending", 0)
    waiting = two.store.waiting()
    assert waiting is not None and waiting.code == "account_unavailable: acc2"
    two.service.instead = None
    await run.run_pass()
    assert state(two, "only") == ("done", 0)


async def test_one_mail_that_fails_alone_still_counts(two: Wired) -> None:
    run = worker(two, max_attempts=2)
    await run.run_pass()
    arrives(two, "only")
    two.service.instead = fails("/messages/only")

    for _ in range(3):
        await run.run_pass()
        two.clock.advance(hours=2)

    assert state(two, "only")[0] == "failed"


async def test_nothing_is_held_against_a_mail_that_went_through(two: Wired) -> None:
    """At the next outage it waits as any other."""
    run = worker(two)
    await run.run_pass()
    arrives(two, "b1")
    two.service.instead = fails("/accounts/acc2/messages")
    await run.run_pass()
    two.service.instead = None
    two.clock.advance(hours=2)
    await run.run_pass()
    assert state(two, "b1") == ("done", 0)

    assert not run.accounts.suspects(two.store.messages()[0].ref)


async def test_no_mail_is_stepped_over_whatever_the_order_of_the_due(
    two: Wired, monkeypatch: pytest.MonkeyPatch
) -> None:
    """All mail of one read of the feed has one time, and a database on a
    server may name such rows in another order each time (measured on
    PostgreSQL 19, 2026-12-22)."""
    run = worker(two)
    await run.run_pass()
    arrives(two, *(f"b{number}" for number in range(10)))
    arrives(two, *(f"a{number}" for number in range(60)), account_id="acc1")
    two.service.instead = fails("/accounts/acc2/messages")
    whole, turned = two.store.due, [False]

    def due(now: datetime, limit: int) -> list[MessageRow]:
        turned[0] = not turned[0]
        rows = whole(now, 1000)
        return (rows[::-1] if turned[0] else rows)[:limit]

    monkeypatch.setattr(two.store, "due", due)
    monkeypatch.setattr(loop, "BATCH", 20)
    await run.run_pass()
    counts = two.store.counts()
    assert (counts["done"], counts["pending"]) == (20, 50)


class _Caller:
    """The gateway with one target that never answers."""

    def __init__(self) -> None:
        self.calls: list[str] = []

    async def hand_over(
        self, target: str, message_id: str, parts: list[dict[str, Any]]
    ) -> Handed:
        self.calls.append(target)
        if target == "dead":
            raise GatewayUnavailableError("no answer")
        return Handed(accepted=target == "alive", refused="no", made="their-1")


async def test_a_target_that_does_not_answer_slows_no_other(tmp_path: Path) -> None:
    path = tmp_path / "handover.json"
    rules = [{"keywords": [f"k-{to}"], "to": to} for to in ("dead", "alive", "never")]
    path.write_text(json.dumps({"rules": rules}), encoding="utf-8")
    caller = _Caller()
    async with wired(tmp_path) as world:
        run = Worker(
            agent=Handover(settings(stage="full", handover_file=path)),
            store=world.store,
            mailbox=world.mailbox,
            gateway=world.gateway,
            now=world.clock,
            handing=Handing(caller=caller, results=Told(), attempts=5),
        )
        await run.run_pass()

        def arrives(name: str, keyword: str) -> None:
            mail = wire_message(name, keywords=[keyword], sender_check="pass")
            world.service.add(mail, "message.updated")

        arrives("a-dead", "k-dead")
        for number in range(7):
            # One the other agent takes, and one it refuses: both answers.
            arrives(f"b{number}", "k-alive" if number % 2 else "k-never")
            assert await run.run_pass() == 60
            assert world.store.waiting() is None
            world.clock.advance(hours=2)

        assert caller.calls.count("dead") == 5
        assert len(caller.calls) == 12
        [row] = [
            r
            for m in world.store.messages()
            for r in world.store.actions(m.ref)
            if r.argument == "dead" and r.ended == "unknown"
        ]
        assert not row.executed
