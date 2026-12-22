"""Lists across accounts: the merge order, the positions, their cursor and
one step on every account."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from benethos_mailbox_common.log import redact
from benethos_mailbox_service.data.models import AccountFailure, MessageSummary
from benethos_mailbox_service.domain.mailbox.merge import (
    Chunk,
    Position,
    Positions,
    advance,
    left_of,
    mark,
    newest_of,
    per_account,
    read,
    written,
)
from benethos_mailbox_service.errors import (
    BadRequestError,
    ProviderError,
    ProviderUnavailableError,
)

START = datetime(2026, 9, 1, tzinfo=UTC)


def at(hour: int, name: str) -> MessageSummary:
    return MessageSummary(id=name, received=START + timedelta(hours=hour))


def chunk(*items: MessageSummary, next_cursor: str | None = None) -> Chunk:
    return Chunk(cursor=None, items=list(items), next_cursor=next_cursor)


def test_the_newest_of_every_account_first() -> None:
    windows = {
        "acc_a": [chunk(at(9, "a9"), at(5, "a5"))],
        "acc_b": [chunk(at(7, "b7"), at(1, "b1"))],
    }
    taken = newest_of(windows, 3)
    assert [(item.id, account) for item, account in taken] == [
        ("a9", "acc_a"),
        ("b7", "acc_b"),
        ("a5", "acc_a"),
    ]


def test_an_account_is_taken_in_its_own_order() -> None:
    """IMAP gives messages by arrival: one filed late with an old date
    stays where the account put it, so nothing after it is skipped."""
    windows = {"acc_a": [chunk(at(9, "a9"), at(1, "late"), at(8, "a8"))]}
    taken = [item.id for item, _ in newest_of(windows, 2)]
    assert taken == ["a9", "late"]


def test_the_position_after_what_was_handed_out() -> None:
    start = Position("all", None)
    window = [
        Chunk(cursor=None, items=[at(3, "x"), at(2, "y")], next_cursor="c2"),
        Chunk(cursor="c2", items=[at(1, "z")], next_cursor="c3"),
    ]
    assert advance(start, window, 1) == Position("all", None, (mark("x"),))
    assert advance(start, window, 2) == Position("all", "c2")
    assert advance(start, window, 3) == Position("all", "c3")
    window[-1].next_cursor = None
    assert advance(start, window, 3) == Position("all", None, done=True)


def test_the_positions_and_the_size_are_read_as_written() -> None:
    positions = Positions(
        {
            "acc_a": Position("inbox", "c1", (mark("x"), mark("y"))),
            "acc_b": Position("", None),
            "acc_c": Position("inbox", None, done=True),
        },
        25,
    )
    assert read(written(positions, "q1"), "q1") == positions


def test_the_positions_of_another_search_are_refused() -> None:
    text = written(Positions({}, 10), "q1")
    with pytest.raises(BadRequestError, match="another search"):
        read(text, "q2")


async def test_the_error_of_an_account_that_fails_is_redacted() -> None:
    """As in an error answer: a noted secret a server repeats is masked."""
    redact.note("s3cret-a-server-repeats")

    async def run(account_id: str) -> str:
        raise ProviderError("LOGIN failed with s3cret-a-server-repeats")

    failures: list[AccountFailure] = []
    await per_account(["acc_a"], run, failures)
    assert [f.message for f in failures] == ["LOGIN failed with ***"]


async def test_an_account_that_fails_leaves_the_others() -> None:
    async def run(account_id: str) -> str:
        if account_id == "acc_b":
            raise ProviderUnavailableError("down")
        return account_id.upper()

    failures: list[AccountFailure] = []
    results = await per_account(["acc_a", "acc_b", "acc_c"], run, failures)
    assert results == {"acc_a": "ACC_A", "acc_c": "ACC_C"}
    assert [(f.account_id, f.code) for f in failures] == [
        ("acc_b", "provider_unavailable")
    ]


def test_a_page_read_again_leaves_out_what_it_gave() -> None:
    """Whatever left it or came to it meanwhile. What was given and is
    still there stays noted, the rest needs no place in the cursor."""
    given = (mark("a"), mark("b"), mark("c"))
    page = [at(9, "new"), at(5, "b"), at(4, "d"), at(3, "e")]
    found = left_of("c1", page, "c2", given)
    assert [item.id for item in found.items] == ["new", "d", "e"]
    assert found.given == (mark("b"),)
    assert advance(Position("all", "c1", given), [found], 1) == Position(
        "all", "c1", (mark("b"), mark("new"))
    )
