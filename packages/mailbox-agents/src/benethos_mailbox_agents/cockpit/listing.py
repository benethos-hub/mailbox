"""The result list of an instance: the messages narrowed by what the
address asks for, a page at a time, with the count of matches and the
choices to narrow by. The position of a page travels in the address as
one value, checked like every other before it is used."""

from __future__ import annotations

import base64
import binascii
import json
from dataclasses import dataclass, replace
from datetime import UTC, datetime

from ..errors import MailboxAgentError
from ..records import MessageRef
from ..runtime.review import Entry, collect
from ..store import Instance, MessageRow, Narrowed, Position, Store
from .views import Choice, MailboxFactory, Results, link_part, result_of, safe_text

__all__ = [
    "NO_KEYWORD",
    "Neighbours",
    "NotAChoiceError",
    "neighbours",
    "position_of",
    "results",
    "token_of",
]

# The keyword of the address for the messages without one. No keyword
# can be it, as KEYWORD_FORM of the contract starts a keyword with a
# letter or a digit.
NO_KEYWORD = "-"


class NotAChoiceError(ValueError):
    """A keyword or a label the state of the instance does not hold."""


@dataclass(frozen=True, slots=True)
class Neighbours:
    """The messages right before and after one in the order of a list,
    each as the part of its address below the instance, and the position
    of the newer one, after which the page of the list starts that holds
    the message."""

    newer: str | None
    older: str | None
    start: Position | None


def token_of(position: Position) -> str:
    """``position`` as one value for an address."""
    parts = [position.created.isoformat(), position.account_id, position.message_id]
    return base64.urlsafe_b64encode(json.dumps(parts).encode()).decode().rstrip("=")


def position_of(token: str) -> Position:
    """The position of ``token``. One that is not a time and two ids
    raises :class:`ValueError`."""
    try:
        raw = base64.urlsafe_b64decode(token + "=" * (-len(token) % 4))
        parts = json.loads(raw.decode())
    except (
        binascii.Error,
        UnicodeDecodeError,
        json.JSONDecodeError,
        # Brackets in brackets, thousands of them.
        RecursionError,
    ):
        raise ValueError("not a position") from None
    if not (
        isinstance(parts, list)
        and len(parts) == 3
        and all(isinstance(part, str) and part for part in parts)
    ):
        raise ValueError("not a position")
    created = datetime.fromisoformat(parts[0])
    if created.tzinfo is None:
        raise ValueError("not a position")
    try:
        created = created.astimezone(UTC)
    except OverflowError:
        # A time UTC cannot write, at the ends of the calendar.
        raise ValueError("not a position") from None
    return Position(created, parts[1], parts[2])


async def _entries(
    store: Store, mailbox: MailboxFactory | None, *, limit: int, narrowed: Narrowed
) -> tuple[list[Entry], bool]:
    """The entries, and whether the mailbox service was asked and did
    not answer: then they are read again with their ids alone."""
    if mailbox is not None:
        try:
            async with mailbox() as reader:
                found = await collect(store, reader, limit=limit, narrowed=narrowed)
            return found, False
        except MailboxAgentError:
            pass
    found = await collect(store, None, limit=limit, narrowed=narrowed)
    return found, mailbox is not None


def _choices(store: Store, narrowed: Narrowed) -> tuple[dict[str, int], dict[str, int]]:
    """The keywords and the labels of the state with their counts. A
    keyword or a label of ``narrowed`` they do not hold raises
    :class:`NotAChoiceError`."""
    keywords, labels = store.keyword_counts(), store.label_counts()
    if narrowed.keyword is not None and narrowed.keyword not in keywords:
        raise NotAChoiceError("not a keyword of this instance")
    if narrowed.label is not None and narrowed.label not in labels:
        raise NotAChoiceError("not a label of this instance")
    return keywords, labels


def _at(row: MessageRow) -> Position:
    return Position(row.created, row.ref.account_id, row.ref.message_id)


def _link(row: MessageRow | None) -> str | None:
    if row is None:
        return None
    return f"{link_part(row.ref.account_id)}/{link_part(row.ref.message_id)}"


def neighbours(file: Instance, ref: MessageRef, narrowed: Narrowed) -> Neighbours:
    """The neighbours of the message of ``ref`` within the list that
    ``narrowed`` asks for, its position left out. A message that no longer
    matches has them by its place. A keyword or a label the state does not
    hold raises :class:`NotAChoiceError`."""
    with file.open() as store:
        _choices(store, narrowed)
        row = store.message(ref)
        if row is None:
            return Neighbours(None, None, None)
        at = _at(row)
        newer = store.newer(replace(narrowed, before=None), at)
        older = store.listed(replace(narrowed, before=at), 1)
    return Neighbours(
        _link(newer),
        _link(older[0] if older else None),
        None if newer is None else _at(newer),
    )


def _counts(found: dict[str, int]) -> tuple[Choice, ...]:
    return tuple(
        Choice(value, safe_text(value), count) for value, count in found.items()
    )


async def results(
    file: Instance,
    mailbox: MailboxFactory | None,
    *,
    limit: int,
    narrowed: Narrowed | None = None,
) -> Results:
    """The newest ``limit`` messages of ``file`` that match ``narrowed``,
    with subject and sender only when ``mailbox`` is given and answers,
    the count of matches, where the next page starts and the choices,
    among them how many have no keyword. A
    keyword or a label the state does not hold raises
    :class:`NotAChoiceError`."""
    narrowed = narrowed or Narrowed()
    with file.open() as store:
        keywords, labels = _choices(store, narrowed)
        entries, unanswered = await _entries(
            store, mailbox, limit=limit, narrowed=narrowed
        )
        older = None
        if entries:
            last = entries[-1].row
            after = Position(last.created, last.ref.account_id, last.ref.message_id)
            follows = replace(narrowed, before=after)
            older = after if store.listed(follows, 1) else None
        count = store.matching(narrowed)
        without = store.matching(Narrowed(no_keyword=True))
    return Results(
        tuple(result_of(entry) for entry in entries),
        unanswered,
        partly=any(entry.away for entry in entries),
        count=count,
        older=older,
        keywords=_counts(keywords),
        labels=_counts(labels),
        without=without,
    )
