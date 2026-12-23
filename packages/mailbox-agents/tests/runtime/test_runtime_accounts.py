"""One account that does not answer, while the mailbox service and the
other accounts do: its mail waits, the rest goes on."""

from __future__ import annotations

import logging
from datetime import timedelta

import httpx
import pytest

from benethos_mailbox_agents.contract import (
    Action,
    ActionRequest,
    Context,
    Route,
    Trigger,
)
from benethos_mailbox_agents.records import Event, MailMessage

from ..agents_fake import wire_message
from ..agents_helpers import Echo, Wired, settings, worker
from .accounts_helpers import OTHER, Waits, arrives, down, fails, gap, ref, state
from .sends_helpers import Sender


async def test_the_other_account_is_done_in_the_same_pass(
    two: Wired, caplog: pytest.LogCaptureFixture
) -> None:
    run = worker(two, max_attempts=2)
    await run.run_pass()
    arrives(two, "b1", "b2", "b3", "b4", "b5")
    arrives(two, "a1", account_id="acc1")
    two.service.instead = fails("/accounts/acc2/")

    with caplog.at_level(logging.WARNING, logger="benethos_mailbox_agents"):
        for _ in range(12):
            assert await run.run_pass() == 60
            two.clock.advance(hours=1)

    assert state(two, "a1", "acc1") == ("done", 0)
    assert {state(two, f"b{i}") for i in range(1, 6)} == {("pending", 0)}
    waiting = two.store.waiting()
    assert waiting is not None and waiting.code == "account_unavailable: acc2"
    # One line when it begins, none in the passes after.
    assert [r.getMessage() for r in caplog.records].count(
        "echo found account acc2 away and goes on without it: "
        "AccountUnavailableError(account_unavailable)"
    ) == 1

    two.service.instead = None
    await run.run_pass()

    assert {state(two, f"b{i}") for i in range(1, 6)} == {("done", 0)}
    assert two.store.waiting() is None


async def test_an_account_away_is_asked_twice_and_then_rests(two: Wired) -> None:
    run = worker(two)
    await run.run_pass()
    arrives(two, *(f"b{i}" for i in range(20)))
    two.service.instead = fails("/accounts/acc2/")
    two.service.requests.clear()

    await run.run_pass()
    first = [r for r in two.service.requests if "acc2" in r.url.path]
    await run.run_pass()

    assert len(first) == 2
    assert [r for r in two.service.requests if "acc2" in r.url.path] == first


async def test_a_mail_that_fails_alone_counts_its_attempts(two: Wired) -> None:
    run = worker(two, max_attempts=2)
    await run.run_pass()
    arrives(two, "bad", "b1", "b2")
    two.service.instead = fails("/messages/bad")

    for _ in range(4):
        await run.run_pass()
        two.clock.advance(hours=1)

    assert state(two, "bad")[0] == "failed"
    assert state(two, "b1") == state(two, "b2") == ("done", 0)
    assert two.store.waiting() is None


async def test_two_mails_that_fail_wait_for_a_third(two: Wired) -> None:
    """Two in a row pass for an account that is away. The next mail it
    answers for tells, and is asked before them."""
    run = worker(two, max_attempts=1)
    await run.run_pass()
    arrives(two, "bad1", "bad2")
    two.service.instead = fails("/messages/bad")
    await run.run_pass()
    assert state(two, "bad1") == state(two, "bad2") == ("pending", 0)

    arrives(two, "b1")
    two.clock.advance(hours=1)
    await run.run_pass()

    assert state(two, "b1") == ("done", 0)
    assert state(two, "bad1")[0] == state(two, "bad2")[0] == "failed"


async def test_an_account_not_granted_now_loses_no_mail(two: Wired) -> None:
    """The service hides an account the user lost for a while: its answer
    404 says nothing of the messages."""
    run = worker(two)
    await run.run_pass()
    arrives(two, "b1", "b2")
    two.service.instead = fails("/accounts/acc2/")
    await run.run_pass()
    two.clock.advance(hours=1)
    folders = two.service.folders.pop(OTHER)

    def hidden(request: httpx.Request) -> httpx.Response | None:
        if "/accounts/acc2/" in request.url.path:
            return httpx.Response(
                404, json={"error": {"code": "not_found", "message": "x"}}
            )
        return None

    two.service.instead = hidden
    await run.run_pass()
    assert state(two, "b1") == state(two, "b2") == ("pending", 0)

    two.service.instead = None
    two.service.folders[OTHER] = folders
    two.clock.advance(hours=1)
    await run.run_pass()
    assert state(two, "b1") == state(two, "b2") == ("done", 0)


async def test_an_agent_that_sends_goes_on_without_an_account_not_granted(
    two: Wired,
) -> None:
    """Its rights are judged on the accounts granted. The one named and not
    granted for the moment is away, as for every other agent."""

    class Asking(Sender):
        limits = Echo.limits

    two.service.me_accounts["acc1"] = {
        "operations": ["create_draft", "send_draft", "list_outbox", "update_message"],
        "sending": [{"recipients": ["books@example.org"], "max_sends_per_day": 5}],
        "capabilities": ["drafts", "keywords", "sender_check"],
    }
    del two.service.folders[OTHER]
    run = worker(two, Asking(settings(stage="full", accounts=["acc1", OTHER])))
    await run.run_pass()
    arrives(two, "a1", account_id="acc1")

    assert await run.run_pass() == 60

    assert state(two, "a1", "acc1") == ("done", 0)


class Watching(Echo):
    """Marks what it observes, and what is due by its tick."""

    triggers = Trigger(routes={"message.updated": Route.OBSERVE}, tick=True)

    async def observe(
        self, message: MailMessage, context: Context
    ) -> list[ActionRequest]:
        return [ActionRequest(Action.ADD_KEYWORD, message.ref, keyword=self.keyword)]

    async def tick(self, now: object, context: Context) -> list[ActionRequest]:
        return [
            ActionRequest(Action.ADD_KEYWORD, ref("due", a), keyword=self.keyword)
            for a in ("acc2", "acc1")
        ]

    def select(self, event: Event) -> Route | None:
        return self.triggers.routes.get(event.type)


async def test_updates_and_the_tick_go_on_without_the_account(two: Wired) -> None:
    run = worker(two, Watching(settings(stage="full", tick_seconds=60)))
    await run.run_pass()
    for account in ("acc2", "acc1"):
        for message_id in ("m1", "m2", "due"):
            two.service.add(wire_message(message_id, account_id=account), None)
            if message_id != "due":
                two.service.change("message.updated", message_id, account)
    two.service.instead = fails("/accounts/acc2/")
    two.clock.advance(minutes=5)

    await run.run_pass()

    kept = two.service.messages
    assert [kept[("acc1", m)]["keywords"] for m in ("m1", "m2", "due")] == [
        ["echo"]
    ] * 3
    assert two.store.cursor() == "0"

    two.service.instead = None
    two.clock.advance(hours=1)
    before = len(two.service.writes())
    await run.run_pass()

    assert [kept[("acc2", m)]["keywords"] for m in ("m1", "m2", "due")] == [
        ["echo"]
    ] * 3
    # What was observed before is not observed again.
    assert not [
        path for path, _ in two.service.writes()[before:] if path.endswith("acc1/m1")
    ]
    assert two.store.cursor() == "4"


async def test_a_wait_grows_and_ends_with_the_first_answer(two: Wired) -> None:
    run = worker(two)
    await run.run_pass()
    arrives(two, "b1", "b2")
    two.service.instead = fails("/accounts/acc2/")
    waits = []
    for _ in range(3):
        await run.run_pass()
        resting = run.accounts._resting[OTHER]
        waits.append(resting.until - two.clock())
        two.clock.moment = resting.until

    assert waits[0] < waits[1] < waits[2] <= timedelta(hours=1)

    two.service.instead = None
    await run.run_pass()
    assert run.accounts.away == []


async def test_after_an_expired_feed_the_other_accounts_catch_up(
    two: Wired, caplog: pytest.LogCaptureFixture
) -> None:
    """The mail of the gap in the account that answers is done in the same
    pass, and its new mail in the next ones. The rest waits for its own."""
    run = worker(two)
    await run.run_pass()
    gap(two)
    two.service.instead = down(two)

    with caplog.at_level(logging.WARNING, logger="benethos_mailbox_agents"):
        assert await run.run_pass() == 60
        assert state(two, "gap", "acc1") == ("done", 0)
        arrives(two, "later", account_id="acc1")
        for _ in range(4):
            two.clock.advance(hours=1)
            assert await run.run_pass() == 60

    assert state(two, "later", "acc1") == ("done", 0)
    assert two.store.message(ref("gap")) is None
    # Kept until the last account caught up, for a restart in between.
    assert two.store.cursor() == "0"
    waiting = two.store.waiting()
    assert waiting is not None and waiting.code == "account_unavailable: acc2"
    said = [record.getMessage() for record in caplog.records]
    assert sum("expired" in line for line in said) == 1

    two.service.instead = None
    two.clock.advance(hours=1)
    await run.run_pass()

    assert state(two, "gap") == ("done", 0)
    assert two.store.cursor() == two.service.state
    assert two.store.waiting() is None


async def test_a_restart_in_between_loses_no_mail(two: Wired) -> None:
    await worker(two).run_pass()
    gap(two)
    two.service.instead = down(two)
    await worker(two).run_pass()
    two.service.instead = None

    await worker(two).run_pass()

    assert state(two, "gap", "acc1") == state(two, "gap") == ("done", 0)
    assert two.store.cursor() == two.service.state


async def test_an_account_not_granted_now_catches_up_once_it_is(two: Wired) -> None:
    """The service leaves it out of a list without a word."""
    run = worker(two)
    await run.run_pass()
    gap(two)
    two.service.instead = down(two)
    await run.run_pass()
    two.service.instead = None
    folders = two.service.folders.pop(OTHER)
    for _ in range(3):
        two.clock.advance(hours=1)
        await run.run_pass()
    assert two.store.message(ref("gap")) is None

    two.service.folders[OTHER] = folders
    two.clock.advance(hours=1)
    await run.run_pass()

    assert state(two, "gap") == ("done", 0)


async def test_a_feed_that_expires_once_more_starts_anew(two: Wired) -> None:
    run = worker(two)
    await run.run_pass()
    gap(two)
    two.service.instead = down(two)
    await run.run_pass()
    two.service.expired = {"0", "3"}
    two.service.feed += [{}] * 2
    two.service.instead = None

    for _ in range(3):
        two.clock.advance(hours=1)
        await run.run_pass()

    assert state(two, "gap", "acc1") == state(two, "gap") == ("done", 0)
    assert two.store.cursor() == "5"


async def test_one_mail_that_cannot_be_read_ends_no_catch_up(two: Wired) -> None:
    """Asked as often as any message, then left: its account answers."""
    run = worker(two, Waits(settings(stage="full", max_attempts=2)))
    await run.run_pass()
    gap(two)
    two.service.add(wire_message("bad", subject="Your invoice", account_id=OTHER), None)
    two.service.instead = fails("/messages/bad")

    for _ in range(6):
        await run.run_pass()
        two.clock.advance(hours=1)

    assert state(two, "gap", "acc1") == state(two, "gap") == ("done", 0)
    assert two.store.message(ref("bad")) is None
    assert two.store.cursor() == two.service.state
