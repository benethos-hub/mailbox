"""A list the service answers page by page, and a page across accounts
in which one of them may not have answered."""

from __future__ import annotations

from collections.abc import AsyncIterator, Awaitable, Callable

from benethos_mailbox_client import MessageSummary, Page

from ...errors import AccountUnavailableError, MailboxUnavailableError

__all__ = ["answered", "items"]


async def items(
    read: Callable[[str | None], Awaitable[Page]],
) -> AsyncIterator[MessageSummary]:
    """The items of a list the service answers page by page: ``read``
    answers the page at a cursor, None for the first, and the next page
    is read while one names a cursor. A caller that stops early reads no
    further page."""
    cursor: str | None = None
    while True:
        page = await read(cursor)
        for item in page.items:
            yield item
        cursor = page.next_cursor
        if not cursor:
            return


def answered(page: Page, alone: str | None = None) -> Page:
    """A page across accounts, when every account answered. An account
    that cannot list the folder asked, such as POP3 a folder but the
    inbox, has none to give. Any other that did not answer raises
    :class:`MailboxUnavailableError`, naming its id and code, and
    ``alone``, the one account asked for, :class:`AccountUnavailableError`."""
    away = [n for n in page.incomplete if n.code != "not_supported"]
    if away:
        named = ", ".join(f"{n.account_id} ({n.code})" for n in away)
        said = f"accounts did not answer: {named}"
        if alone is not None:
            raise AccountUnavailableError(said, alone)
        raise MailboxUnavailableError(said)
    return page
