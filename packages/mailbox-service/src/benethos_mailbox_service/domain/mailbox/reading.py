"""Reads under our stable message ids: a message, the summaries of
several, the folders of each, an attachment. Each read goes through
``Calls``, which translates our ids and follows a message another client
moved. A read changes nothing of ours, so it records no change.
"""

from __future__ import annotations

from ...data.models import AttachmentContent, Message, MessageSummary
from ...data.providers import Places, Reads
from ...errors import MessageNotFoundError, missing_message
from ..sync import SyncService
from .calls import Calls, public


class Reading:
    def __init__(self, calls: Calls, sync: SyncService) -> None:
        self._calls = calls
        self._sync = sync

    async def message(self, account_id: str, message_id: str) -> Message:
        """The message behind one of our ids, as the provider names it."""
        return await self._calls.on_message(
            account_id, message_id, lambda p, native: p.get_message(native)
        )

    async def summaries(
        self, account_id: str, ids: list[str]
    ) -> dict[str, MessageSummary]:
        """The summaries of the messages behind ``ids`` that are there, under
        our ids, with the threads the index keeps. Those the provider does
        not find where the index says get one sync for all of them and a
        second read, as ``on_message`` does for one. A read: no change of
        ours, so neither ``writing`` nor ``pausing``."""
        natives = {i: n for i, n in self._sync.natives(account_id, ids).items() if n}
        found = await self._summaries_of(account_id, natives)
        missing = {i: n for i, n in natives.items() if i not in found}
        if missing and self._sync.mapped(account_id):
            moved = await self._sync.follow(account_id, missing)
            found.update(await self._summaries_of(account_id, moved))
        threads = self._sync.thread_ids(account_id, list(found))
        return {
            i: public(summary, i, account_id, threads.get(i))
            for i, summary in found.items()
        }

    async def _summaries_of(
        self, account_id: str, natives: dict[str, str]
    ) -> dict[str, MessageSummary]:
        """One read of the provider, its summaries by our ids."""
        if not natives:
            return {}
        read = await self._calls.call(
            account_id, lambda p: p.summaries(list(natives.values()))
        )
        return {i: read[n] for i, n in natives.items() if n in read}

    async def places(self, account_id: str, ids: list[str]) -> dict[str, list[str]]:
        """Each message's folders: from the index, or asked of the provider
        where the account keeps none. Empty for one not found."""
        found: dict[str, list[str]] = {}
        for message_id in ids:
            folder = self._sync.folder_of(account_id, message_id)
            if folder is not None:
                found[message_id] = [folder]
                continue
            try:
                found[message_id] = await self._calls.on_message(
                    account_id, message_id, _folders_of
                )
            except MessageNotFoundError:
                found[message_id] = []
        return found

    async def attachment(
        self, account_id: str, message_id: str, attachment_id: str
    ) -> AttachmentContent:
        return await self._calls.on_message(
            account_id,
            message_id,
            lambda p, native: p.get_attachment(native, attachment_id),
        )


async def _folders_of(provider: Reads, native: str) -> list[str]:
    """A message's folders, read without its content where the provider
    can."""
    if isinstance(provider, Places):
        found = await provider.folders_of([native])
        if native not in found:
            raise missing_message(native)
        return found[native]
    return list((await provider.get_message(native)).folder_ids)
