"""Lists across accounts: where each account stands, the merge order, the
cursor that carries it, and running one step on every account at once."""

from __future__ import annotations

import hashlib
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any, TypeVar

import anyio

from benethos_mailbox_common.log import redact

from ...common import opaque
from ...common.chunks import batched
from ...data.models import AccountFailure, MessageSummary, received_or_written
from ...errors import BadRequestError, MailboxServiceError
from .. import paging

T = TypeVar("T")

_CURSOR_PREFIX = "x_"


@dataclass
class Position:
    """Where one account stands in a list across accounts."""

    # Empty while the account could not say which folder has the role.
    folder_id: str
    cursor: str | None  # the account's own cursor of the page to read next
    # The marks of that page's messages already given. Not how many: a
    # message archived or a new one since would move the rest.
    given: tuple[str, ...] = ()
    done: bool = False


@dataclass(frozen=True)
class Window:
    """How an account is read for one page of the list: in pages of
    ``size``, until ``limit`` messages are at hand."""

    size: int
    limit: int


# A mark is the start of a digest of the provider's id: long enough that
# two messages of one page do not share it.
_MARK_BYTES = 6
_MARK = 8  # characters of one mark, six bytes in base64


def mark(native_id: str) -> str:
    """A short stand-in for a provider's id in the cursor."""
    digest = hashlib.sha256(native_id.encode("utf-8")).digest()
    return opaque.to_base64(digest[:_MARK_BYTES])


# The cursor goes into a URL, and the web server takes 16 KiB for the
# request line and the headers. Measured 2026-12-22: about 300 characters
# an account, 11 for each mark.
_CURSOR_LENGTH = 12_000
_PER_ACCOUNT = 300
_PER_MARK = 11
_SMALLEST_PAGE = 10


def page_size(limit: int, accounts: int) -> int:
    """The size of the pages an account is read in for a list of ``limit``
    messages: as many, or fewer where the marks of a page begun in each of
    ``accounts`` would make the cursor too long for a URL. Each account
    then reads more pages for one of the list."""
    room = _CURSOR_LENGTH // max(accounts, 1) - _PER_ACCOUNT
    return min(limit, max(_SMALLEST_PAGE, room // _PER_MARK))


@dataclass
class Chunk:
    """A page of an account: what is left of it to give, and the marks of
    what was given of it before and is still there."""

    cursor: str | None
    items: list[MessageSummary]
    next_cursor: str | None
    given: tuple[str, ...] = ()


def left_of(
    cursor: str | None,
    items: list[MessageSummary],
    next_cursor: str | None,
    given: tuple[str, ...] = (),
) -> Chunk:
    """The page read again, without what it gave."""
    marks = [mark(item.id) for item in items]
    before = set(given)
    return Chunk(
        cursor,
        [i for i, m in zip(items, marks, strict=True) if m not in before],
        next_cursor,
        tuple(m for m in marks if m in before),
    )


def newest_first(item: MessageSummary) -> tuple[bool, float]:
    when = received_or_written(item)
    return (when is None, -when.timestamp() if when else 0.0)


def newest_of(
    windows: dict[str, list[Chunk]], limit: int
) -> list[tuple[MessageSummary, str]]:
    """The newest ``limit`` items of the windows, with their account, newest
    first. Each account gives a start of its own order, since its position
    counts what it gave: of the accounts' next items, the newest is taken
    first. A provider whose order is not by date (IMAP's by arrival) is
    then never skipped or given twice, though a page may hold a message
    older than one of the next page. A window that ran out before its
    account did ends the merge: its next message may be newer than any
    left of the others."""
    queues = [
        (account_id, [item for chunk in window for item in chunk.items])
        for account_id, window in windows.items()
    ]
    more = [window[-1].next_cursor is not None for window in windows.values()]
    heads = [0] * len(queues)
    taken: list[tuple[MessageSummary, str]] = []
    while len(taken) < limit:
        if any(
            more[n] and heads[n] == len(items) for n, (_, items) in enumerate(queues)
        ):
            break
        waiting = [
            (newest_first(items[heads[n]]), n)
            for n, (_, items) in enumerate(queues)
            if heads[n] < len(items)
        ]
        if not waiting:
            break
        _, n = min(waiting)
        account_id, items = queues[n]
        taken.append((items[heads[n]], account_id))
        heads[n] += 1
    return sorted(taken, key=lambda pair: newest_first(pair[0]))


def advance(position: Position, window: list[Chunk], consumed: int) -> Position:
    """The position after ``consumed`` items of ``window`` were handed out."""
    for chunk in window:
        if consumed < len(chunk.items):
            gave = tuple(mark(item.id) for item in chunk.items[:consumed])
            return Position(position.folder_id, chunk.cursor, chunk.given + gave)
        consumed -= len(chunk.items)
    last = window[-1].next_cursor
    if last is None:
        return Position(position.folder_id, None, done=True)
    return Position(position.folder_id, last)


@dataclass(frozen=True)
class Positions:
    """Where each account stands, and the size of the pages it is read in
    (``page_size``)."""

    at: dict[str, Position]
    size: int


def encode_cursor(positions: Positions, query: str) -> str:
    state = {
        a: [p.folder_id, p.cursor, "".join(p.given), p.done]
        for a, p in positions.at.items()
    }
    return paging.encode_cursor(
        _CURSOR_PREFIX, {"q": query, "at": state, "size": positions.size}
    )


def decode_cursor(value: str, query: str) -> Positions:
    """Where each account stands. A cursor of another search, folder or
    filter is refused: its positions mean nothing for this one."""

    def positions(state: Any) -> Positions:
        if state["q"] != query:
            raise BadRequestError(
                "the cursor belongs to another search: start without it"
            )
        size = int(state["size"])
        if not 1 <= size <= paging.LARGEST:
            raise ValueError(size)
        return Positions(
            {
                account_id: Position(folder_id, cursor, _marks(given), bool(done))
                for account_id, (folder_id, cursor, given, done) in state["at"].items()
            },
            size,
        )

    return paging.decode_cursor(_CURSOR_PREFIX, value, positions)


def _marks(joined: str) -> tuple[str, ...]:
    return tuple("".join(part) for part in batched(joined, _MARK))


async def per_account(
    account_ids: list[str],
    run: Callable[[str], Awaitable[T]],
    failures: list[AccountFailure],
) -> dict[str, T]:
    """``run`` for every account at once. An account that fails goes to
    ``failures`` instead of failing the rest, its message redacted as an
    error answer's is."""
    results: dict[str, T] = {}

    async def one(account_id: str) -> None:
        try:
            results[account_id] = await run(account_id)
        except MailboxServiceError as exc:
            failures.append(
                AccountFailure(
                    account_id=account_id,
                    code=exc.code,
                    message=redact.redact(exc.message),
                )
            )

    async with anyio.create_task_group() as group:
        for account_id in account_ids:
            group.start_soon(one, account_id)
    return results
