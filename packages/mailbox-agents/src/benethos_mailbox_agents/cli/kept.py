"""One client of the mailbox service for the cockpit, kept while it
serves pages, in place of one opened and closed for each page."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import AbstractAsyncContextManager, AsyncExitStack, asynccontextmanager
from dataclasses import dataclass
from typing import TypeVar

from ..errors import MailboxRefusedError
from ..records import Headline, MessageRef
from ..sources.mailbox import Mailbox

__all__ = ["KeptMailbox"]

T = TypeVar("T")


@dataclass
class _Client:
    """One client opened, and how many calls are under way on it."""

    mailbox: Mailbox
    stack: AsyncExitStack[bool | None]
    calls: int = 0


class KeptMailbox:
    """The mailbox service over one client, opened when a page first asks
    for it and closed by :meth:`aclose`. A token the service refuses drops
    the client, so the next page opens one with the token read anew from
    the settings, as a changed secret file needs. A client dropped is
    closed after the last call under way on it: another page may be
    waiting for its answer."""

    def __init__(self, opens: Callable[[], AbstractAsyncContextManager[Mailbox]]):
        self._opens = opens
        self._client: _Client | None = None
        self._lock = asyncio.Lock()

    @asynccontextmanager
    async def use(self) -> AsyncIterator[KeptMailbox]:
        """This, for one page: the client stays open after it."""
        yield self

    async def headline(self, ref: MessageRef) -> Headline:
        return await self._asked(lambda mailbox: mailbox.headline(ref))

    async def headlines(self, refs: list[MessageRef]) -> dict[MessageRef, Headline]:
        return await self._asked(lambda mailbox: mailbox.headlines(refs))

    async def _asked(self, ask: Callable[[Mailbox], Awaitable[T]]) -> T:
        client = await self._taken()
        try:
            return await ask(client.mailbox)
        except MailboxRefusedError as exc:
            if exc.token_refused and self._client is client:
                self._client = None
            raise
        finally:
            client.calls -= 1
            if client.calls == 0 and self._client is not client:
                await client.stack.aclose()

    async def _taken(self) -> _Client:
        """The client, opened when there is none, with this call on it."""
        async with self._lock:
            if self._client is None:
                stack = AsyncExitStack[bool | None]()
                self._client = _Client(
                    await stack.enter_async_context(self._opens()), stack
                )
            self._client.calls += 1
            return self._client

    async def aclose(self) -> None:
        async with self._lock:
            client, self._client = self._client, None
            if client is not None and client.calls == 0:
                await client.stack.aclose()
