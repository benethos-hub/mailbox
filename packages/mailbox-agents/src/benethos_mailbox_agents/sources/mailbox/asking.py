"""What every call of the mailbox service passes: the client, the wait at
a limit, whether an account is granted, and the folders kept."""

from __future__ import annotations

import time
from collections.abc import Awaitable, Callable
from types import TracebackType
from typing import Self, TypeVar

from benethos_mailbox_client import MailboxClient, Message

from ...errors import AccountUnavailableError, MessageGoneError
from ...records import FolderRef
from ..folders import with_paths
from .calls import Pause, call, no_wait

__all__ = ["Asking"]

T = TypeVar("T")

# How long the accounts granted are believed where no pass asks for them
# anew, in seconds, such as in the cockpit.
_GRANTED_FOR = 60.0
# The operation the service asks of an account for the feed across accounts.
_CHANGES = "list_all_changes"


class Asking:
    """One client of the mailbox service, and how it is asked."""

    def __init__(self, client: MailboxClient) -> None:
        self._client = client
        self._folders: dict[str, dict[str, FolderRef]] = {}
        # The accounts granted, asked once a pass when one is not found,
        # and until when they are believed.
        self._granted: tuple[str, ...] | None = None
        self._granted_until = 0.0
        # How a limit of the service is waited out: not at all, but for a
        # worker, which sets its own wait. It writes progress and ends with
        # the worker.
        self.pause: Pause = no_wait

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(
        self,
        kind: type[BaseException] | None,
        error: BaseException | None,
        trace: TracebackType | None,
    ) -> None:
        await self.aclose()

    async def aclose(self) -> None:
        await self._client.aclose()

    async def _ask(
        self, ask: Callable[[], Awaitable[T]], account_id: str | None = None
    ) -> T:
        """Make a call, one about ``account_id`` where it names one. A 404
        for an account that is not granted now says nothing of a message:
        the service hides such an account. It is away as one whose provider
        is, and its messages wait."""
        try:
            return await call(ask, self.pause, account_id=account_id)
        except MessageGoneError:
            if account_id is None:
                raise
            if self._granted is None or time.monotonic() >= self._granted_until:
                self._granted = await self.accounts()
                self._granted_until = time.monotonic() + _GRANTED_FOR
            if account_id in self._granted:
                raise
            raise AccountUnavailableError(
                "the account is not granted to the agent's user now", account_id
            ) from None

    async def accounts(self) -> tuple[str, ...]:
        """The ids of the accounts the user is granted, as ``get_me``
        answers them. ``list_accounts`` answers a user with ``mail.read``
        and ``mail.write`` alone no account (measured 2026-11-18)."""
        found = await self._ask(self._client.get_me)
        return tuple(account.id for account in found.accounts)

    async def in_feed(self) -> tuple[str, ...]:
        """The ids of the accounts whose changes the feed names. ``get_me``
        names an account by any right on it, the feed leaves one out
        without a word where the user may not read its changes."""
        found = await self._ask(self._client.get_me)
        return tuple(a.id for a in found.accounts if _CHANGES in a.operations)

    def forget_folders(self) -> None:
        """Read the folders anew when next asked. A folder renamed keeps
        its id with Microsoft, Gmail and JMAP: a kept list would go on
        naming its old path. The accounts granted as well."""
        self._folders.clear()
        self._granted = None

    async def folders(
        self, account_id: str, *, fresh: bool = False
    ) -> dict[str, FolderRef]:
        """The folders of an account by id, each with its path. Kept until
        ``fresh`` asks for them again, or until :meth:`forget_folders`."""
        if fresh or account_id not in self._folders:
            found = await self._ask(
                lambda: self._client.list_folders(account_id), account_id
            )
            self._folders[account_id] = with_paths(found)
        return self._folders[account_id]

    async def folder_at(self, account_id: str, path: str) -> FolderRef | None:
        """The folder at ``path``, ``/`` between the names, asked once more
        of the service before it counts as missing."""
        for fresh in (False, True):
            for folder in (await self.folders(account_id, fresh=fresh)).values():
                if folder.path == path:
                    return folder
        return None

    async def _read(self, account_id: str, message_id: str) -> Message:
        return await self._ask(
            lambda: self._client.get_message(account_id, message_id), account_id
        )
