"""One agent's view of the mailbox service: the class :class:`Mailbox`
over one client, with what the agents need of the service and nothing
else."""

from __future__ import annotations

from collections.abc import Awaitable, Iterable
from datetime import date
from functools import partial
from typing import TypeVar

from benethos_mailbox_client import (
    Page,
)
from benethos_mailbox_common.mail import beside

from ... import __version__
from ...errors import (
    MailboxRefusedError,
    ServiceVersionError,
)
from ...records import (
    EVENTS,
    Event,
    FolderRef,
    Headline,
    MailMessage,
    MessageRef,
    SendGrant,
    SendRights,
    Thread,
)
from ..answers import as_described
from ..versions import matches, shown, taken
from .mappers import as_headline, as_message, as_thread, as_thread_entry
from .paging import answered, items
from .writing import Writing

__all__ = ["Mailbox"]

T = TypeVar("T")

# The size of one page of the feed and of a message list.
_PAGE = 200
# The messages the service reads by id in one request.
_SUMMARIES = 100

# How each refusal of a service of another version ends.
_RUN_MATCHING = ": run the agents of the same version as the service"


class Mailbox(Writing):
    """One agent's view of the mailbox service, over one client."""

    # -- the service itself ---------------------------------------------------------

    async def version(self) -> str:
        """The version the service names at ``/v1/health``, to any valid
        token without a right. Raises :class:`ServiceVersionError` when it
        names none, or refuses other than the token: a service that does
        not answer as a matching one does not match. A refused token is
        the :class:`MailboxRefusedError` of every other call."""
        try:
            found = await self._ask(self._client.get_health)
        except MailboxRefusedError as exc:
            if exc.token_refused:
                raise
            raise ServiceVersionError(
                "the mailbox service names no version at /v1/health, and these "
                f"agents take the service {taken()}{_RUN_MATCHING}"
            ) from None
        return found.version

    async def ensure_matching(self) -> str:
        """The version of the service, once it matches this package's.
        Raises :class:`ServiceVersionError` for any other."""
        found = await self.version()
        if not matches(found):
            raise ServiceVersionError(
                f"the mailbox service runs {shown(found)!r}, and these agents "
                f"{__version__} take the service {taken()}{_RUN_MATCHING}"
            )
        return found

    # -- the change feed ----------------------------------------------------------

    async def start(self, accounts: list[str] | None = None) -> str:
        """The state to read the feed from, from now on."""
        found = await self._ask(
            lambda: self._client.list_all_changes(accounts=accounts or None)
        )
        return found.state

    async def changes(
        self, since: str, accounts: list[str] | None = None
    ) -> tuple[list[Event], str]:
        """Every change after ``since``, pages followed, and the new state.
        Raises :class:`ChangesExpiredError` for a state the service no
        longer keeps changes for."""
        events: list[Event] = []
        state = since
        while True:
            read = partial(
                self._client.list_all_changes,
                accounts=accounts or None,
                since=state,
                limit=_PAGE,
            )
            found = await self._ask(read)
            events += [
                Event(
                    type=change.type,
                    ref=MessageRef(account_id=change.account_id, message_id=change.id),
                    at=change.at,
                )
                for change in found.changes
                if change.type in EVENTS
            ]
            state = found.state
            if not found.more:
                return events, state

    async def recent(
        self,
        since: date,
        accounts: list[str] | None = None,
        *,
        roles: tuple[str, ...],
    ) -> list[MessageRef]:
        """The messages from ``since`` on in the folders of ``roles``,
        received or sent, for a backfill. The service lists the inbox alone when
        no folder is named, so each role is asked for by itself. An account
        that did not answer ends the backfill with
        :class:`MailboxUnavailableError`, so its messages are not left out
        without a word, and with :class:`AccountUnavailableError` where it
        is the one asked for."""
        alone = accounts[0] if accounts and len(accounts) == 1 else None
        refs: dict[MessageRef, None] = {}
        for role in roles:

            async def read(cursor: str | None, role: str = role) -> Page:
                page = await self._ask(
                    lambda: self._client.list_all_messages(
                        accounts=accounts or None,
                        folder=role,
                        after=since.isoformat(),
                        limit=_PAGE,
                        cursor=cursor,
                    )
                )
                return answered(page, alone)

            async for item in items(read):
                if item.account_id:
                    ref = MessageRef(account_id=item.account_id, message_id=item.id)
                    refs[ref] = None
        return list(refs)

    async def recent_in(
        self, account_id: str, folder_id: str, since: date
    ) -> list[MessageRef]:
        """The messages from ``since`` on in one folder of one account, named
        by its id: the service lists a folder by its id per account, not by
        its path and not across accounts (measured 2026-11-18)."""

        def read(cursor: str | None) -> Awaitable[Page]:
            return self._ask(
                lambda: self._client.list_messages(
                    account_id,
                    folder=folder_id,
                    after=since.isoformat(),
                    limit=_PAGE,
                    cursor=cursor,
                ),
                account_id,
            )

        return [
            MessageRef(account_id=account_id, message_id=item.id)
            async for item in items(read)
        ]

    # -- reading ---------------------------------------------------------------------

    async def reaches(self, account_id: str) -> None:
        """Ask the provider of the account for something small. Raises
        :class:`AccountUnavailableError` when it does not answer. The list
        of its folders would not do: for POP3 the service answers it
        without the server."""
        await self._ask(
            lambda: self._client.list_messages(account_id, limit=1), account_id
        )

    async def headline(self, ref: MessageRef) -> Headline:
        """Subject and sender alone, without a list of the folders."""
        found = await self._read(ref.account_id, ref.message_id)
        return as_headline(ref, found)

    async def headlines(self, refs: Iterable[MessageRef]) -> dict[MessageRef, Headline]:
        """Subject and sender of many, a request per account and per
        ``_SUMMARIES``. One the service does not find is left out."""
        by_account: dict[str, dict[str, MessageRef]] = {}
        for ref in refs:
            by_account.setdefault(ref.account_id, {})[ref.message_id] = ref
        found: dict[MessageRef, Headline] = {}
        for account_id, wanted in by_account.items():
            ids = list(wanted)
            for start in range(0, len(ids), _SUMMARIES):
                part = ids[start : start + _SUMMARIES]
                read = partial(self._client.get_message_summaries, account_id, part)
                for item in await self._ask(read, account_id):
                    if (named := wanted.get(item.id)) is not None:
                        found[named] = as_headline(named, item)
        return found

    async def message(self, ref: MessageRef) -> MailMessage:
        found = await self._read(ref.account_id, ref.message_id)
        with as_described():
            folders = await _refs(self, ref.account_id, found.folder_ids)
        html = len(found.html_body or "")
        return await beside.beside_the_loop(html, as_message, ref, found, folders)

    async def thread(self, account_id: str, thread_id: str) -> Thread:
        """A thread, its messages oldest first, each without its text."""
        found = await self._ask(
            lambda: self._client.get_thread(account_id, thread_id), account_id
        )
        messages = []
        for item in found.messages:
            with as_described():
                folders = await _refs(self, account_id, item.folder_ids)
            messages.append(as_thread_entry(account_id, item, folders))
        return as_thread(found, messages)

    async def sending_all(self) -> dict[str, SendRights]:
        """What the user may do to send from each account it is granted,
        from one ``get_me``: its rights there, each grant that allows
        sending, and the capabilities of the account."""
        found = await self._ask(self._client.get_me)
        return {
            account.id: SendRights(
                account_id=account.id,
                operations=account.operations,
                grants=tuple(
                    SendGrant(s.recipients, s.max_per_day) for s in account.sending
                ),
                capabilities=account.capabilities,
            )
            for account in found.accounts
        }


async def _refs(
    mailbox: Mailbox, account_id: str, ids: list[str]
) -> tuple[FolderRef, ...]:
    """The folders of ``ids``, read anew once when one is not known."""
    known = await mailbox.folders(account_id)
    if any(i not in known for i in ids):
        known = await mailbox.folders(account_id, fresh=True)
    return tuple(known[i] for i in ids if i in known)
