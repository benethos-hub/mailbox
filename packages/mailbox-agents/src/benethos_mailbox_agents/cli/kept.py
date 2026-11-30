"""One client of the mailbox service for the cockpit, kept while it
serves pages, in place of one opened and closed for each page."""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager, AsyncExitStack, asynccontextmanager

import anyio

from ..errors import MailboxRefusedError
from ..records import Headline, MessageRef
from ..sources.mailbox import Mailbox

__all__ = ["KeptMailbox"]


class KeptMailbox:
    """The mailbox service over one client, opened when a page first asks
    for it and closed by :meth:`aclose`. A token the service refuses drops
    the client, so the next page opens one with the token read anew from
    the settings, as a changed secret file needs."""

    def __init__(self, opens: Callable[[], AbstractAsyncContextManager[Mailbox]]):
        self._opens = opens
        self._stack: AsyncExitStack | None = None
        self._mailbox: Mailbox | None = None
        self._lock = anyio.Lock()

    @asynccontextmanager
    async def use(self) -> AsyncIterator[KeptMailbox]:
        """This, for one page: the client stays open after it."""
        yield self

    async def headline(self, ref: MessageRef) -> Headline:
        mailbox = await self._opened()
        try:
            return await mailbox.headline(ref)
        except MailboxRefusedError as exc:
            if exc.token_refused:
                await self.aclose()
            raise

    async def _opened(self) -> Mailbox:
        async with self._lock:
            if self._mailbox is None:
                stack = AsyncExitStack()
                self._mailbox = await stack.enter_async_context(self._opens())
                self._stack = stack
            return self._mailbox

    async def aclose(self) -> None:
        async with self._lock:
            stack, self._stack, self._mailbox = self._stack, None, None
            if stack is not None:
                await stack.aclose()
