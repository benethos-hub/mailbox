"""The cockpit's one client of the mailbox service: opened once for many
pages, dropped when the service refuses its token, closed at the end."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from typing import Any, cast

import pytest

from benethos_mailbox_agents.cli.kept import KeptMailbox
from benethos_mailbox_agents.errors import ConfigError, MailboxRefusedError
from benethos_mailbox_agents.records import Headline, MessageRef
from benethos_mailbox_agents.sources.mailbox import Mailbox

REF = MessageRef(account_id="acc1", message_id="m1")


class _Opened:
    """Counts the clients opened and closed, and answers each headline,
    or raises ``refusal`` once."""

    def __init__(self) -> None:
        self.opened = 0
        self.closed = 0
        self.refusal: MailboxRefusedError | None = None
        self.fails = False

    async def headline(self, ref: MessageRef) -> Headline:
        if self.refusal is not None:
            refusal, self.refusal = self.refusal, None
            raise refusal
        return Headline(ref=ref, subject="Hello")

    async def headlines(self, refs: list[MessageRef]) -> dict[MessageRef, Headline]:
        return {ref: await self.headline(ref) for ref in refs}

    def opens(self) -> AbstractAsyncContextManager[Mailbox]:
        @asynccontextmanager
        async def client() -> AsyncIterator[Any]:
            if self.fails:
                raise ConfigError("the mailbox service: no URL")
            self.opened += 1
            try:
                yield self
            finally:
                self.closed += 1

        return cast(AbstractAsyncContextManager[Mailbox], client())


async def _headline(kept: KeptMailbox) -> Headline:
    async with kept.use() as reader:
        return await reader.headline(REF)


async def test_one_client_serves_every_page_until_closed() -> None:
    found = _Opened()
    kept = KeptMailbox(found.opens)

    for _ in range(3):
        assert (await _headline(kept)).subject == "Hello"

    assert (found.opened, found.closed) == (1, 0)
    await kept.aclose()
    assert found.closed == 1


async def test_a_refused_token_drops_the_client() -> None:
    found = _Opened()
    kept = KeptMailbox(found.opens)
    await _headline(kept)
    found.refusal = MailboxRefusedError("refused", status=401, reason="unauthorized")

    with pytest.raises(MailboxRefusedError):
        await _headline(kept)
    await _headline(kept)

    assert (found.opened, found.closed) == (2, 1)


async def test_a_dropped_client_is_closed_after_the_last_page_on_it() -> None:
    """A page refused drops the client while another waits for its answer
    on it: that one gets it, and the next page opens a new client."""
    found = _Opened()
    waits, goes_on = asyncio.Event(), asyncio.Event()
    answer = found.headline

    async def slow(ref: MessageRef) -> Headline:
        waits.set()
        await goes_on.wait()
        assert found.closed == 0
        return Headline(ref=ref, subject="Late")

    found.headline = slow  # type: ignore[method-assign]
    kept = KeptMailbox(found.opens)
    page = asyncio.create_task(_headline(kept))
    await waits.wait()
    found.headline = answer  # type: ignore[method-assign]
    found.refusal = MailboxRefusedError("refused", status=401, reason="unauthorized")

    with pytest.raises(MailboxRefusedError):
        await _headline(kept)
    assert (await _headline(kept)).subject == "Hello"
    goes_on.set()

    assert (await page).subject == "Late"
    assert (found.opened, found.closed) == (2, 1)


async def test_headlines_go_through_the_kept_client_too() -> None:
    found = _Opened()
    kept = KeptMailbox(found.opens)
    async with kept.use() as reader:
        assert (await reader.headlines([REF]))[REF].subject == "Hello"
    found.refusal = MailboxRefusedError("refused", status=401, reason="unauthorized")

    with pytest.raises(MailboxRefusedError):
        await kept.headlines([REF])

    assert (found.opened, found.closed) == (1, 1)


async def test_another_refusal_keeps_the_client() -> None:
    found = _Opened()
    kept = KeptMailbox(found.opens)
    await _headline(kept)
    found.refusal = MailboxRefusedError("gone", status=404, reason="not_found")

    with pytest.raises(MailboxRefusedError):
        await _headline(kept)
    await _headline(kept)

    assert (found.opened, found.closed) == (1, 0)


async def test_a_client_that_cannot_open_is_tried_with_the_next_page() -> None:
    found = _Opened()
    found.fails = True
    kept = KeptMailbox(found.opens)

    with pytest.raises(ConfigError):
        await _headline(kept)
    found.fails = False
    await _headline(kept)

    assert found.opened == 1
    await kept.aclose()
    await kept.aclose()
    assert found.closed == 1
