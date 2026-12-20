"""One agent's view of the mailbox service: the class :class:`Mailbox`
over one client, with what the agents need of the service and nothing
else."""

from __future__ import annotations

from collections.abc import AsyncIterator, Awaitable, Callable, Iterable
from datetime import date
from types import TracebackType

from benethos_mailbox_client import (
    MailboxClient,
    MessageSummary,
    Page,
    Reference,
    message_body,
)

from ... import __version__
from ...errors import (
    MailboxRefusedError,
    MailboxUnavailableError,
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
    SharedFile,
    Thread,
)
from ..answers import as_described, sound, sound_or_none
from ..folders import with_paths
from ..versions import matches, shown, taken
from .calls import call
from .mappers import as_headline, as_message, as_thread, as_thread_entry

__all__ = ["Mailbox"]

# The size of one page of the feed and of a message list.
_PAGE = 200
# The messages the service reads by id in one request.
_SUMMARIES = 100

# How each refusal of a service of another version ends.
_RUN_MATCHING = ": run the agents of the same version as the service"


async def _items(
    read: Callable[[str | None], Awaitable[Page]],
) -> AsyncIterator[MessageSummary]:
    """The items of a list the service answers page by page: ``read``
    asks for the page at a cursor, None for the first, and the next page
    is read while one names a cursor. A caller that stops early reads no
    further page."""
    cursor: str | None = None
    while True:
        page = await call(read(cursor))
        for item in page.items:
            yield item
        cursor = page.next_cursor
        if not cursor:
            return


def _answered(page: Page) -> Page:
    """A page across accounts, when every account answered. An account
    that cannot list the folder asked, such as POP3 a folder but the
    inbox, has none to give. Any other that did not answer raises
    :class:`MailboxUnavailableError`, naming its id and code."""
    away = [n for n in page.incomplete if n.code != "not_supported"]
    if away:
        named = ", ".join(f"{n.account_id} ({n.code})" for n in away)
        raise MailboxUnavailableError(f"accounts did not answer: {named}")
    return page


class Mailbox:
    """One agent's view of the mailbox service, over one client."""

    def __init__(self, client: MailboxClient) -> None:
        self._client = client
        self._folders: dict[str, dict[str, FolderRef]] = {}

    async def __aenter__(self) -> Mailbox:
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

    # -- the service itself ---------------------------------------------------------

    async def version(self) -> str:
        """The version the service names at ``/v1/health``, to any valid
        token without a right. Raises :class:`ServiceVersionError` when it
        names none, or refuses other than the token: a service that does
        not answer as a matching one does not match. A refused token is
        the :class:`MailboxRefusedError` of every other call."""
        try:
            found = await call(self._client.get_health())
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
        found = await call(self._client.list_all_changes(accounts=accounts or None))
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
            found = await call(
                self._client.list_all_changes(
                    accounts=accounts or None, since=state, limit=_PAGE
                )
            )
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
        without a word."""
        refs: dict[MessageRef, None] = {}
        for role in roles:

            async def read(cursor: str | None, role: str = role) -> Page:
                return _answered(
                    await self._client.list_all_messages(
                        accounts=accounts or None,
                        folder=role,
                        after=since.isoformat(),
                        limit=_PAGE,
                        cursor=cursor,
                    )
                )

            async for item in _items(read):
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
            return self._client.list_messages(
                account_id,
                folder=folder_id,
                after=since.isoformat(),
                limit=_PAGE,
                cursor=cursor,
            )

        return [
            MessageRef(account_id=account_id, message_id=item.id)
            async for item in _items(read)
        ]

    # -- reading ---------------------------------------------------------------------

    async def accounts(self) -> tuple[str, ...]:
        """The ids of the accounts the user is granted, as ``get_me``
        answers them. ``list_accounts`` answers a user with ``mail.read``
        and ``mail.write`` alone no account (measured 2026-11-18)."""
        found = await call(self._client.get_me())
        return tuple(account.id for account in found.accounts)

    def forget_folders(self) -> None:
        """Read the folders anew when next asked. A folder renamed keeps
        its id with Microsoft, Gmail and JMAP: a kept list would go on
        naming its old path."""
        self._folders.clear()

    async def folders(
        self, account_id: str, *, fresh: bool = False
    ) -> dict[str, FolderRef]:
        """The folders of an account by id, each with its path. Kept until
        ``fresh`` asks for them again, or until :meth:`forget_folders`."""
        if fresh or account_id not in self._folders:
            found = await call(self._client.list_folders(account_id))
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

    async def _refs(self, account_id: str, ids: list[str]) -> tuple[FolderRef, ...]:
        known = await self.folders(account_id)
        if any(i not in known for i in ids):
            known = await self.folders(account_id, fresh=True)
        return tuple(known[i] for i in ids if i in known)

    async def headline(self, ref: MessageRef) -> Headline:
        """Subject and sender alone, without a list of the folders."""
        found = await call(self._client.get_message(ref.account_id, ref.message_id))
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
                read = self._client.get_message_summaries(account_id, part)
                for item in await call(read):
                    if (named := wanted.get(item.id)) is not None:
                        found[named] = as_headline(named, item)
        return found

    async def message(self, ref: MessageRef) -> MailMessage:
        found = await call(self._client.get_message(ref.account_id, ref.message_id))
        with as_described():
            folders = await self._refs(ref.account_id, found.folder_ids)
        return as_message(ref, found, folders)

    async def thread(self, account_id: str, thread_id: str) -> Thread:
        """A thread, its messages oldest first, each without its text."""
        found = await call(self._client.get_thread(account_id, thread_id))
        messages = []
        for item in found.messages:
            with as_described():
                folders = await self._refs(account_id, item.folder_ids)
            messages.append(as_thread_entry(account_id, item, folders))
        return as_thread(found, messages)

    # -- the actions -------------------------------------------------------------------

    async def create_folder(self, account_id: str, path: str) -> FolderRef:
        """Make the folder at ``path``, below a parent that exists. Answers
        it with its path. Its parent missing is a refusal, as is a name the
        service already knows in the same case. Another case is not
        refused by the service (measured 2026-11-18), the caller compares."""
        parent_path, _, name = path.rpartition("/")
        parent_id: str | None = None
        if parent_path:
            parent = await self.folder_at(account_id, parent_path)
            if parent is None:
                raise MailboxRefusedError(
                    "the parent folder does not exist", reason="parent_missing"
                )
            parent_id = parent.id
        made = await call(self._client.create_folder(account_id, name, parent_id))
        known = await self.folders(account_id, fresh=True)
        if made.id in known:
            return known[made.id]
        return FolderRef(id=made.id, name=sound(made.name), role=made.role, path=path)

    async def add_keyword(self, ref: MessageRef, keyword: str) -> None:
        await call(
            self._client.update_message(
                ref.account_id, ref.message_id, add_keywords=[keyword]
            )
        )

    async def remove_keyword(self, ref: MessageRef, keyword: str) -> None:
        await call(
            self._client.update_message(
                ref.account_id, ref.message_id, remove_keywords=[keyword]
            )
        )

    async def move(self, ref: MessageRef, folder_id: str) -> None:
        """Move a message into the folder ``folder_id``, out of the others."""
        await call(
            self._client.update_message(
                ref.account_id, ref.message_id, folder_ids=[folder_id]
            )
        )

    async def draft_forward(
        self, ref: MessageRef, recipients: Iterable[str], forward_as: str
    ) -> str:
        """Put a forward of the message to ``recipients`` into the drafts
        folder of its account, ``inline`` or as an ``attachment``, with no
        text of its own: the service sets the subject. Answers the id of
        the draft. Nothing is sent."""
        body = message_body(
            to=[(address, "") for address in recipients],
            cc=[],
            bcc=[],
            subject="",
            text="",
            html=None,
            reference=Reference(ref.message_id, "forward", forward_as=forward_as),
        )
        made = await call(self._client.create_draft(ref.account_id, body))
        return made.id

    async def send_draft(self, account_id: str, draft_id: str, key: str) -> str:
        """Hand the draft ``draft_id`` to the outbox of its account, which
        sends it in the background, tries again while the provider is away,
        and never sends it twice. ``key`` is the ``Idempotency-Key``: the
        same key answers the same job for 24 hours. Answers the id of the
        job. A draft that is gone is refused as a message gone, one that
        waits with a job already or a send the grant does not allow as a
        refusal."""
        job = await call(self._client.queue_draft(account_id, draft_id, key))
        return job.id

    async def send_state(self, account_id: str, job_id: str) -> str:
        """Where the job ``job_id`` of the outbox stands: ``queued``,
        ``sending``, ``copying``, ``sent``, ``failed``, ``unknown`` or
        ``cancelled``. A job the service does not know is a message gone."""
        job = await call(self._client.get_outbox_job(account_id, job_id))
        return job.state

    async def share(self, ref: MessageRef, attachment_id: str) -> SharedFile:
        """A link to the attachment ``attachment_id`` of the message for
        another service, which fetches it once, without a token, in the
        lifetime the service gives. Needs the right ``share_attachment``.
        The link is never logged."""
        made = await call(
            self._client.share_attachment(ref.account_id, ref.message_id, attachment_id)
        )
        return SharedFile(
            url=made.url.get_secret_value(),
            expires_at=made.expires_at,
            filename=sound_or_none(made.filename),
            content_type=made.content_type,
            size=made.size,
        )

    async def sending_all(self) -> dict[str, SendRights]:
        """What the user may do to send from each account it is granted,
        from one ``get_me``: its rights there, each grant that allows
        sending, and the capabilities of the account."""
        found = await call(self._client.get_me())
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

    async def forward_drafted(
        self, ref: MessageRef, recipients: Iterable[str]
    ) -> str | None:
        """The id of a forward of the message to exactly ``recipients``
        among the drafts of its account, page by page, or None."""
        wanted = sorted(address.casefold() for address in recipients)
        forwards = (ref.message_id, "forward")

        def read(cursor: str | None) -> Awaitable[Page]:
            return self._client.list_drafts(ref.account_id, cursor=cursor)

        async for draft in _items(read):
            if sorted(a.email.casefold() for a in draft.to) != wanted:
                continue
            whole = await call(self._client.get_message(ref.account_id, draft.id))
            named = whole.reference
            if named and (named.message_id, named.action) == forwards:
                return draft.id
        return None
