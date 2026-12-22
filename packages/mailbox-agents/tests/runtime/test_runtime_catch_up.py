"""A mail that cannot be read while its account answers: in the catch-up
after an expired feed, with news of other accounts between the passes,
and in the command ``backfill``, which has no later pass."""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from types import SimpleNamespace
from typing import Any

import pytest

from benethos_mailbox_agents.cli import commands
from benethos_mailbox_agents.errors import (
    AccountUnavailableError,
    MailboxUnavailableError,
)

from ..agents_fake import wire_message
from ..agents_helpers import Wired, settings, worker
from .accounts_helpers import OTHER, Waits, fails, gap, ref, state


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
