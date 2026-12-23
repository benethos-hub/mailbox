"""A mail that cannot be read while its account answers: in the catch-up
after an expired feed, with news of other accounts between the passes,
and in the command ``backfill``, which has no later pass. And the
catch-up of an account that was not granted for a while."""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import timedelta
from types import SimpleNamespace
from typing import Any

import pytest

from benethos_mailbox_agents.cli import commands
from benethos_mailbox_agents.errors import (
    AccountUnavailableError,
    MailboxUnavailableError,
)
from benethos_mailbox_agents.records import MessageRef
from benethos_mailbox_agents.runtime.loop import Worker

from ..agents_fake import wire_message
from ..agents_helpers import Echo, Wired, settings, worker
from .accounts_helpers import OTHER, Waits, arrives, fails, gap, ref, state


@pytest.mark.parametrize("tries", [2, 3, 5])
async def test_news_of_another_account_does_not_start_the_count_again(
    two: Wired, tries: int, caplog: pytest.LogCaptureFixture
) -> None:
    run = worker(two, Waits(settings(stage="full", max_attempts=tries)))
    await run.run_pass()
    gap(two)
    for name in ("bad", "last"):
        mail = wire_message(name, subject="Your invoice", account_id=OTHER)
        two.service.add(mail, None)
    two.service.instead = fails("/messages/bad")

    with caplog.at_level(logging.WARNING, logger="benethos_mailbox_agents"):
        for number in range(tries + 3):
            await run.run_pass()
            two.clock.advance(hours=9)
            new = wire_message(f"n{number}", subject="Your invoice", account_id="acc1")
            two.service.add(new)
        await run.run_pass()

    asked = [r for r in two.service.requests if "/messages/bad" in r.url.path]
    assert len(asked) == tries
    assert two.store.message(ref("bad")) is None
    assert state(two, "last") == state(two, "gap") == ("done", 0)
    assert two.store.cursor() == two.service.state
    assert two.store.waiting() is None


def _taken_away(world: Wired) -> list[dict[str, Any]]:
    """The grant on the other account is taken away: neither ``/me`` nor
    the feed names it. Answers its folders, which give it back."""
    return world.service.folders.pop(OTHER)


@pytest.mark.parametrize("restarts", [False, True])
@pytest.mark.parametrize("named", [[], ["acc1", OTHER]])
async def test_mail_of_an_account_not_granted_for_a_while_is_taken_up(
    two: Wired,
    restarts: bool,
    named: list[str],
    caplog: pytest.LogCaptureFixture,
) -> None:
    """The feed names nothing of it and its state moves on. So the stored
    cursor stays, also over a restart, until the account has caught up."""

    def new() -> Worker:
        return worker(two, Echo(settings(stage="full", accounts=named)))

    run = new()
    await run.run_pass()
    arrives(two, "before")
    await run.run_pass()
    cursor = two.store.cursor()
    folders = _taken_away(two)
    arrives(two, "gap")
    arrives(two, "gap", account_id="acc1")

    with caplog.at_level(logging.WARNING, logger="benethos_mailbox_agents"):
        for number in range(3):
            run = new() if restarts else run
            await run.run_pass()
            arrives(two, f"n{number}", account_id="acc1")
            two.clock.advance(hours=1)

    assert state(two, "gap", "acc1") == state(two, "n0", "acc1") == ("done", 0)
    assert two.store.message(ref("gap")) is None
    assert two.store.cursor() == cursor
    said = [r.getMessage() for r in caplog.records]
    line = "echo found account acc2 left out of the feed and owes it its mail"
    assert said.count(line) == (3 if restarts else 1)
    waiting = two.store.waiting()
    assert waiting is not None and waiting.code == "account_unavailable: acc2"

    two.service.folders[OTHER] = folders
    run = new() if restarts else run
    await run.run_pass()

    assert state(two, "gap") == state(two, "n2", "acc1") == ("done", 0)
    assert two.store.cursor() == two.service.state
    assert two.store.waiting() is None


async def test_mail_of_an_account_that_may_not_be_read_for_a_while_is_taken_up(
    two: Wired,
) -> None:
    """``/me`` still names it for its other rights, the feed does not."""
    run = worker(two, Echo(settings(stage="full")))
    await run.run_pass()
    cursor = two.store.cursor()
    two.service.unread = {OTHER}
    arrives(two, "gap")
    await run.run_pass()
    assert two.store.message(ref("gap")) is None
    assert two.store.cursor() == cursor
    waiting = two.store.waiting()
    assert waiting is not None and waiting.code == "account_unavailable: acc2"

    two.service.unread = set()
    two.clock.advance(hours=1)
    await run.run_pass()

    assert state(two, "gap") == ("done", 0)
    assert two.store.cursor() == two.service.state


@pytest.mark.parametrize("expired", [False, True])
async def test_an_account_never_read_is_not_missed(two: Wired, expired: bool) -> None:
    """One granted for other rights alone from the start holds nothing up,
    neither the feed nor the backfill after one that expired."""
    two.service.unread = {OTHER}
    run = worker(two, Echo(settings(stage="full")))
    await run.run_pass()
    if expired:
        gap(two)
    arrives(two, "a1", account_id="acc1")
    await run.run_pass()

    assert state(two, "a1", "acc1") == ("done", 0)
    assert two.store.message(ref("gap")) is None
    assert two.store.cursor() == two.service.state
    assert two.store.waiting() is None


async def test_a_pass_cut_off_where_an_account_is_missing_loses_no_event(
    two: Wired,
) -> None:
    """The pass that finds the account missing ends early: the next reads
    the same events again."""
    run = worker(two, Waits(settings(stage="full")))
    await run.run_pass()
    _taken_away(two)
    arrives(two, "a1", account_id="acc1")
    two.service.broken = {"a1"}
    with pytest.raises(MailboxUnavailableError):
        await run.run_pass()

    two.service.broken = set()
    await run.run_pass()

    assert state(two, "a1", "acc1") == ("done", 0)


async def test_what_the_agent_follows_there_is_observed_once_it_is_back(
    two: Wired,
) -> None:
    """An update of the time without the grant is in no feed either."""
    run = worker(two)
    await run.run_pass()
    seen: list[str] = []
    whole = run.feed.observe

    async def observe(of: MessageRef) -> bool:
        seen.append(f"{of.account_id}/{of.message_id}")
        return await whole(of)

    run.feed.observe = observe  # type: ignore[method-assign]
    for account_id in ("acc1", OTHER):
        two.service.add(wire_message("item", account_id=account_id), None)
        followed = ref("item", account_id)
        due = two.clock() + timedelta(days=9)
        two.store.open_item(followed, None, due, two.clock())
    folders = _taken_away(two)
    await run.run_pass()
    assert seen == []

    two.service.folders[OTHER] = folders
    two.clock.advance(hours=1)
    await run.run_pass()
    await run.run_pass()

    assert seen == ["acc2/item"]


@pytest.mark.parametrize("kind", ["provider", "service"])
async def test_a_backfill_leaves_a_mail_that_cannot_be_read(
    two: Wired, kind: str
) -> None:
    for name in ("a1", "bad", "z9"):
        two.service.add(wire_message(name, subject="Your invoice"), None)
    if kind == "provider":
        two.service.instead = fails("/messages/bad")
    else:
        two.service.broken = {"bad"}
    run = worker(two, Waits(settings(stage="full")))

    assert await run.backfill(7) == 2

    assert run.feed.left_out == 1
    assert {row.ref.message_id for row in two.store.messages()} == {"a1", "z9"}


async def test_a_backfill_ends_where_the_account_or_the_service_is_away(
    two: Wired, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Then no mail is to blame, and none is left without a word."""
    two.service.add(wire_message("a1", subject="Your invoice"), None)
    run = worker(two, Waits(settings(stage="full")))

    async def away(account_id: str) -> None:
        raise AccountUnavailableError("away", account_id)

    two.service.instead = fails("/messages/a1")
    monkeypatch.setattr(two.mailbox, "reaches", away)
    with pytest.raises(AccountUnavailableError):
        await run.backfill(7)

    async def gone() -> str:
        raise MailboxUnavailableError("away")

    two.service.instead = None
    two.service.broken = {"a1"}
    whole = two.mailbox.ensure_matching
    answers = iter([whole, gone])

    async def once() -> str:
        return await next(answers)()

    monkeypatch.setattr(two.mailbox, "ensure_matching", once)
    with pytest.raises(MailboxUnavailableError):
        await run.backfill(7)
    assert two.store.messages() == []


@pytest.mark.parametrize(("left_out", "code"), [(0, 0), (2, 1)])
async def test_the_command_says_how_many_it_left(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    two: Wired,
    left_out: int,
    code: int,
) -> None:
    async def backfill(days: int, *, again: bool) -> int:
        return 3

    async def drain() -> int:
        return 3

    found = SimpleNamespace(
        agent=SimpleNamespace(label="echo"),
        store=two.store,
        worker=SimpleNamespace(
            backfill=backfill, drain=drain, feed=SimpleNamespace(left_out=left_out)
        ),
    )

    @asynccontextmanager
    async def session(*_: Any) -> AsyncIterator[SimpleNamespace]:
        yield found

    monkeypatch.setattr(commands, "session", session)
    monkeypatch.setattr(commands, "load_agent", lambda name: None)
    assert await commands._backfill("echo", 7, settings()) == code
    said = "echo: 2 could not be read and were left"
    assert (said in capsys.readouterr().out) is bool(left_out)
