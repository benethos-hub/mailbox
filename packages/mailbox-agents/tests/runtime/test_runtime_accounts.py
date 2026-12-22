"""One account that does not answer, while the mailbox service and the
other accounts do: its mail waits, the rest goes on."""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import timedelta
from urllib.parse import unquote

import httpx
import pytest

from benethos_mailbox_agents.contract import (
    Action,
    ActionRequest,
    Context,
    Route,
    Trigger,
)
from benethos_mailbox_agents.records import Event, MailMessage, MessageRef

from ..agents_fake import FOLDERS, wire_message
from ..agents_helpers import Echo, Wired, settings, worker
from .loop_helpers import MATCH

OTHER = "acc2"


def _ref(message_id: str, account_id: str = OTHER) -> MessageRef:
    return MessageRef(account_id=account_id, message_id=message_id)


def _state(world: Wired, message_id: str, account_id: str = OTHER) -> tuple[str, int]:
    row = world.store.message(_ref(message_id, account_id))
    assert row is not None
    return row.state, row.attempts


def _fails(*named: str) -> Callable[[httpx.Request], httpx.Response | None]:
    """A 502 of the provider for each path that holds one of ``named``."""

    def instead(request: httpx.Request) -> httpx.Response | None:
        if any(name in unquote(request.url.path) for name in named):
            return httpx.Response(
                502, json={"error": {"code": "provider_error", "message": "x"}}
            )
        return None

    return instead


@pytest.fixture
def two(world: Wired) -> Wired:
    """Two accounts granted, and a gateway that finds every mail matching."""
    world.service.folders[OTHER] = [dict(f) for f in FOLDERS]
    world.fake_gateway.by_text = lambda text: MATCH
    return world


def _arrives(world: Wired, *ids: str, account_id: str = OTHER) -> None:
    for message_id in ids:
        world.service.add(
            wire_message(message_id, subject="Your invoice", account_id=account_id)
        )


async def test_the_other_account_is_done_in_the_same_pass(
    two: Wired, caplog: pytest.LogCaptureFixture
) -> None:
    run = worker(two, max_attempts=2)
    await run.run_pass()
    _arrives(two, "b1", "b2", "b3", "b4", "b5")
    _arrives(two, "a1", account_id="acc1")
    two.service.instead = _fails("/accounts/acc2/")

    with caplog.at_level(logging.WARNING, logger="benethos_mailbox_agents"):
        for _ in range(12):
            assert await run.run_pass() == 60
            two.clock.advance(hours=1)

    assert _state(two, "a1", "acc1") == ("done", 0)
    assert {_state(two, f"b{i}") for i in range(1, 6)} == {("pending", 0)}
    waiting = two.store.waiting()
    assert waiting is not None and waiting.code == "account_unavailable: acc2"
    # One line when it begins, none in the passes after.
    assert [r.getMessage() for r in caplog.records].count(
        "echo found account acc2 away and goes on without it: "
        "AccountUnavailableError(account_unavailable)"
    ) == 1

    two.service.instead = None
    await run.run_pass()

    assert {_state(two, f"b{i}") for i in range(1, 6)} == {("done", 0)}
    assert two.store.waiting() is None


async def test_an_account_away_is_asked_twice_and_then_rests(two: Wired) -> None:
    run = worker(two)
    await run.run_pass()
    _arrives(two, *(f"b{i}" for i in range(20)))
    two.service.instead = _fails("/accounts/acc2/")
    two.service.requests.clear()

    await run.run_pass()
    first = [r for r in two.service.requests if "acc2" in r.url.path]
    await run.run_pass()

    assert len(first) == 2
    assert [r for r in two.service.requests if "acc2" in r.url.path] == first


async def test_a_mail_that_fails_alone_counts_its_attempts(two: Wired) -> None:
    run = worker(two, max_attempts=2)
    await run.run_pass()
    _arrives(two, "bad", "b1", "b2")
    two.service.instead = _fails("/messages/bad")

    for _ in range(4):
        await run.run_pass()
        two.clock.advance(hours=1)

    assert _state(two, "bad")[0] == "failed"
    assert _state(two, "b1") == _state(two, "b2") == ("done", 0)
    assert two.store.waiting() is None


async def test_two_mails_that_fail_wait_for_a_third(two: Wired) -> None:
    """Two in a row pass for an account that is away. The next mail it
    answers for tells, and is asked before them."""
    run = worker(two, max_attempts=1)
    await run.run_pass()
    _arrives(two, "bad1", "bad2")
    two.service.instead = _fails("/messages/bad")
    await run.run_pass()
    assert _state(two, "bad1") == _state(two, "bad2") == ("pending", 0)

    _arrives(two, "b1")
    two.clock.advance(hours=1)
    await run.run_pass()

    assert _state(two, "b1") == ("done", 0)
    assert _state(two, "bad1")[0] == _state(two, "bad2")[0] == "failed"


async def test_an_account_not_granted_now_loses_no_mail(two: Wired) -> None:
    """The service hides an account the user lost for a while: its answer
    404 says nothing of the messages."""
    run = worker(two)
    await run.run_pass()
    _arrives(two, "b1", "b2")
    folders = two.service.folders.pop(OTHER)

    def hidden(request: httpx.Request) -> httpx.Response | None:
        if "/accounts/acc2/" in request.url.path:
            return httpx.Response(
                404, json={"error": {"code": "not_found", "message": "x"}}
            )
        return None

    two.service.instead = hidden
    await run.run_pass()
    assert _state(two, "b1") == _state(two, "b2") == ("pending", 0)

    two.service.instead = None
    two.service.folders[OTHER] = folders
    two.clock.advance(hours=1)
    await run.run_pass()
    assert _state(two, "b1") == _state(two, "b2") == ("done", 0)


class Watching(Echo):
    """Marks what it observes, and what is due by its tick."""

    triggers = Trigger(routes={"message.updated": Route.OBSERVE}, tick=True)

    async def observe(
        self, message: MailMessage, context: Context
    ) -> list[ActionRequest]:
        return [ActionRequest(Action.ADD_KEYWORD, message.ref, keyword=self.keyword)]

    async def tick(self, now: object, context: Context) -> list[ActionRequest]:
        return [
            ActionRequest(Action.ADD_KEYWORD, _ref("due", a), keyword=self.keyword)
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
    two.service.instead = _fails("/accounts/acc2/")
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
    _arrives(two, "b1", "b2")
    two.service.instead = _fails("/accounts/acc2/")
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


def _gap(world: Wired) -> None:
    """A mail in each account while the feed was not read, and a feed that
    does not reach back to it."""
    for account_id in ("acc1", OTHER):
        world.service.add(
            wire_message("gap", subject="Your invoice", account_id=account_id), None
        )
    world.service.feed = [{}] * 3
    world.service.expired = {"0"}


def _down(world: Wired) -> Callable[[httpx.Request], httpx.Response | None]:
    """The provider of the other account is down: a list across accounts
    that asks it as well names it as incomplete."""
    fails = _fails("/accounts/acc2/")

    def instead(request: httpx.Request) -> httpx.Response | None:
        asked = request.url.params.get_list("accounts")
        if request.url.path != "/v1/messages" or (asked and OTHER not in asked):
            return fails(request)
        page = world.service.listed(request)
        page["items"] = [i for i in page["items"] if i["account_id"] != OTHER]
        named = {"account_id": OTHER, "code": "provider_error", "message": "x"}
        return httpx.Response(200, json={**page, "incomplete": [named]})

    return instead


async def test_after_an_expired_feed_the_other_accounts_catch_up(
    two: Wired, caplog: pytest.LogCaptureFixture
) -> None:
    """The mail of the gap in the account that answers is done in the same
    pass, and its new mail in the next ones. The rest waits for its own."""
    run = worker(two)
    await run.run_pass()
    _gap(two)
    two.service.instead = _down(two)

    with caplog.at_level(logging.WARNING, logger="benethos_mailbox_agents"):
        assert await run.run_pass() == 60
        assert _state(two, "gap", "acc1") == ("done", 0)
        _arrives(two, "later", account_id="acc1")
        for _ in range(4):
            two.clock.advance(hours=1)
            assert await run.run_pass() == 60

    assert _state(two, "later", "acc1") == ("done", 0)
    assert two.store.message(_ref("gap")) is None
    # Kept until the last account caught up, for a restart in between.
    assert two.store.cursor() == "0"
    waiting = two.store.waiting()
    assert waiting is not None and waiting.code == "account_unavailable: acc2"
    said = [record.getMessage() for record in caplog.records]
    assert sum("expired" in line for line in said) == 1

    two.service.instead = None
    two.clock.advance(hours=1)
    await run.run_pass()

    assert _state(two, "gap") == ("done", 0)
    assert two.store.cursor() == two.service.state
    assert two.store.waiting() is None


async def test_a_restart_in_between_loses_no_mail(two: Wired) -> None:
    await worker(two).run_pass()
    _gap(two)
    two.service.instead = _down(two)
    await worker(two).run_pass()
    two.service.instead = None

    await worker(two).run_pass()

    assert _state(two, "gap", "acc1") == _state(two, "gap") == ("done", 0)
    assert two.store.cursor() == two.service.state


async def test_an_account_not_granted_now_catches_up_once_it_is(two: Wired) -> None:
    """The service leaves it out of a list without a word."""
    run = worker(two)
    await run.run_pass()
    _gap(two)
    two.service.instead = _down(two)
    await run.run_pass()
    two.service.instead = None
    folders = two.service.folders.pop(OTHER)
    for _ in range(3):
        two.clock.advance(hours=1)
        await run.run_pass()
    assert two.store.message(_ref("gap")) is None

    two.service.folders[OTHER] = folders
    two.clock.advance(hours=1)
    await run.run_pass()

    assert _state(two, "gap") == ("done", 0)


async def test_a_feed_that_expires_once_more_starts_anew(two: Wired) -> None:
    run = worker(two)
    await run.run_pass()
    _gap(two)
    two.service.instead = _down(two)
    await run.run_pass()
    two.service.expired = {"0", "3"}
    two.service.feed += [{}] * 2
    two.service.instead = None

    for _ in range(3):
        two.clock.advance(hours=1)
        await run.run_pass()

    assert _state(two, "gap", "acc1") == _state(two, "gap") == ("done", 0)
    assert two.store.cursor() == "5"


class _Waits(Echo):
    """Decides mail that carries a keyword, and observes the rest."""

    triggers = Trigger(routes={"message.created": Route.OBSERVE})

    def select(self, event: Event) -> Route | None:
        return self.triggers.routes.get(event.type)

    def decide_again(self, message: MailMessage) -> bool:
        return True


async def test_one_mail_that_cannot_be_read_ends_no_catch_up(two: Wired) -> None:
    """Asked as often as any message, then left: its account answers."""
    run = worker(two, _Waits(settings(stage="full", max_attempts=2)))
    await run.run_pass()
    _gap(two)
    two.service.add(wire_message("bad", subject="Your invoice", account_id=OTHER), None)
    two.service.instead = _fails("/messages/bad")

    for _ in range(6):
        await run.run_pass()
        two.clock.advance(hours=1)

    assert _state(two, "gap", "acc1") == _state(two, "gap") == ("done", 0)
    assert two.store.message(_ref("bad")) is None
    assert two.store.cursor() == two.service.state
