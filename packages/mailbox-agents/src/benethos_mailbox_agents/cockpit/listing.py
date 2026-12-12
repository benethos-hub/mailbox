"""The result list of an instance: the messages narrowed by what the
address asks for, a page at a time, with the count of matches and the
choices to narrow by."""

from __future__ import annotations

from dataclasses import replace

from ..errors import MailboxAgentError
from ..runtime.review import Entry, collect
from ..store import Instance, Narrowed, Position, Store
from .views import Count, MailboxFactory, Results, _result

__all__ = ["NotAChoiceError", "results"]


class NotAChoiceError(ValueError):
    """A keyword or a label the state of the instance does not hold."""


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


def _counts(found: dict[str, int]) -> tuple[Count, ...]:
    return tuple(Count(name, count) for name, count in found.items())


async def results(
    file: Instance,
    mailbox: MailboxFactory | None,
    *,
    limit: int,
    narrowed: Narrowed | None = None,
) -> Results:
    """The newest ``limit`` messages of ``file`` that match ``narrowed``,
    with subject and sender only when ``mailbox`` is given and answers,
    the count of matches, where the next page starts and the choices. A
    keyword or a label the state does not hold raises
    :class:`NotAChoiceError`."""
    narrowed = narrowed or Narrowed()
    with file.open() as store:
        keywords, labels = store.keyword_counts(), store.label_counts()
        if narrowed.keyword is not None and narrowed.keyword not in keywords:
            raise NotAChoiceError("not a keyword of this instance")
        if narrowed.label is not None and narrowed.label not in labels:
            raise NotAChoiceError("not a label of this instance")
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
    return Results(
        tuple(_result(entry) for entry in entries),
        unanswered,
        count=count,
        older=older,
        keywords=_counts(keywords),
        labels=_counts(labels),
    )
