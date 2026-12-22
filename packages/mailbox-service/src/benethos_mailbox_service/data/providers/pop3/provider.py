"""The POP3 adapter: one account, one mailbox, no folders, no flags.

POP3 knows one mailbox, read and deleted by message number, with a unique
id per message (UIDL). It has no folders, no flags, no search and no push
(CONCEPT 5.2). The adapter offers the inbox as the one folder, lists and
reads its messages, and deletes them for good. Sending goes over SMTP
when the settings name a server.

A POP3 session sees the mailbox as it was at its login, and the server
locks the mailbox while it lasts. So every step logs in, does its work and
ends the session, under the account's lock, in a worker thread. The
credential is decrypted right before the login and not kept. ``Guard``
paces the steps as for IMAP (CONCEPT 5.9).
"""

from __future__ import annotations

from collections.abc import Callable
from functools import partial
from typing import TypeVar

from benethos_mailbox_common.values import secret

from ....common.chunks import batched
from ....common.settable import Settable
from ....errors import (
    MailboxServiceError,
    NotSupportedError,
    missing_message,
)
from ...mail import ThreadHeaders, apart, authentication, convert, parse
from ...models import (
    Abilities,
    AttachmentContent,
    Capability,
    CredentialKind,
    Folder,
    MailServer,
    Message,
    MessageFilter,
    MessageSummary,
    Page,
    SentMessage,
    ServerProtocol,
)
from ...protocols import POP3_PORTS, Pick, Pop3Session, Server, SmtpSession
from ..base import CredentialReader, ProviderSettings
from ..guard import REAL_TIME, Pace, Timing
from ..mailserver import (
    PROBE_TIMEOUT,
    MailServerAdapter,
    capabilities_of,
    login_settings,
)
from ..rules import After
from ..sender import SmtpFactory
from ..settings import server_of
from . import mappers

T = TypeVar("T")

SessionFactory = Callable[[Server], Pop3Session]

# Message-ID headers read per session during a sync.
HEADER_BATCH = 200


def settings_from(
    servers: list[MailServer], credential: CredentialKind, email: str
) -> dict[str, str | int | bool]:
    """The settings of a POP3 account from discovered servers, as
    ``Pop3Provider`` reads them. Empty without a POP3 server."""
    pop3 = server_of(servers, ServerProtocol.POP3)
    if pop3 is None or credential is CredentialKind.OAUTH:
        return {}
    return login_settings(pop3, servers, email)


def probe_session(server: Server) -> Pop3Session:
    return Pop3Session(server, timeout=PROBE_TIMEOUT)


async def probe(
    host: str,
    port: int,
    security: str,
    address: str | None = None,
    session_factory: SessionFactory = probe_session,
) -> frozenset[str]:
    """The capabilities of a POP3 server, read without logging in."""
    return await capabilities_of(
        session_factory, "POP3", POP3_PORTS, host, port, security, address
    )


class Pop3Provider(MailServerAdapter):
    """Reads, deletes for good and, with an SMTP server, sends. No
    flags, folders, drafts or search: it implements neither ``Writes`` nor
    ``Drafts``, and the domain answers those with 501."""

    protocol = "POP3"
    account = "a POP3 account"
    ports = POP3_PORTS
    # Without stable ids the sync polls the mailbox and compares its unique
    # ids, as for IMAP without IDLE. The ids never move, so the mapping the
    # domain keeps stays as it was.
    stable_ids = False
    indexed_threads = False

    def __init__(
        self,
        settings: ProviderSettings,
        credentials: CredentialReader,
        session_factory: SessionFactory = Pop3Session,
        timing: Timing = REAL_TIME,
        smtp_factory: SmtpFactory = SmtpSession,
        pick: Pick | None = None,
        pace: Settable[Pace] | None = None,
    ) -> None:
        """``pick`` checks the host of each connection, POP3 and SMTP.
        ``pace`` is how fast steps go, unless the settings name a rate."""
        super().__init__(
            settings,
            credentials,
            timing=timing,
            smtp_factory=smtp_factory,
            pick=pick,
            pace=pace,
        )
        self._session = session_factory(self._server)

    # --- Reads, Deletes, Sends ------------------------------------------------

    async def list_folders(self) -> list[Folder]:
        return [mappers.inbox()]

    async def list_messages(
        self,
        folder_id: str,
        *,
        limit: int,
        cursor: str | None,
        search: MessageFilter | None = None,
    ) -> Page[MessageSummary]:
        mappers.check_folder(folder_id)
        if search is not None and search.model_dump(exclude_defaults=True):
            raise NotSupportedError("a POP3 mailbox cannot be searched")
        start = mappers.parse_cursor(cursor) if cursor else None
        return await self._run(
            lambda session: _list(session, limit, start, self._trust)
        )

    async def authserv_ids(self, limit: int) -> list[list[str | None]]:
        return await self._run(lambda session: _authserv_ids(session, limit))

    async def get_message(self, message_id: str) -> Message:
        uid = mappers.unique_id(message_id)
        return await apart(
            await self.get_raw(message_id),
            lambda raw: mappers.message(parse.ParsedMessage(raw), uid, self._trust),
        )

    async def get_attachment(
        self, message_id: str, attachment_id: str
    ) -> AttachmentContent:
        return await apart(
            await self.get_raw(message_id),
            lambda raw: convert.attachment_of(raw, attachment_id),
        )

    async def get_raw(self, message_id: str) -> bytes:
        uid = mappers.unique_id(message_id)
        return await self._run(lambda session: _message(session, uid, message_id))

    async def send(self, raw: bytes, sender: str, recipients: list[str]) -> SentMessage:
        refused = await self._send_smtp(raw, sender, recipients)
        # POP3 has no folder to keep a copy in.
        return SentMessage(refused=refused)

    async def delete_messages(
        self, message_ids: list[str], permanent: bool
    ) -> dict[str, MessageSummary | None | MailboxServiceError]:
        if not permanent:
            raise NotSupportedError(
                "a POP3 mailbox has no trash: a message can only be deleted for good"
            )
        wanted: dict[str, str] = {}
        results: dict[str, MessageSummary | None | MailboxServiceError] = {}
        for message_id in message_ids:
            try:
                wanted[message_id] = mappers.unique_id(message_id)
            except MailboxServiceError as exc:
                results[message_id] = exc
        if wanted:
            results.update(
                await self._retrying(
                    lambda session, retried: _delete(session, wanted, retried),
                    commit=True,
                )
            )
        return results

    # --- for the sync worker ---------------------------------------------------

    async def folder_states(self) -> dict[str, str]:
        uids = await self._run(_unique_ids)
        uids_digest = secret.digest("\n".join(uids))[:32]
        return {mappers.folder_id(): f"{len(uids)}.{uids_digest}"}

    async def folder_contents(self, folder_id: str) -> list[str]:
        mappers.check_folder(folder_id)
        return [mappers.message_id(uid) for uid in await self._run(_unique_ids)]

    async def message_headers(self, message_ids: list[str]) -> dict[str, ThreadHeaders]:
        return await self._per_batch(message_ids, _thread_headers)

    async def summaries(self, message_ids: list[str]) -> dict[str, MessageSummary]:
        """From the headers, like a page."""
        return await self._per_batch(
            message_ids, partial(_summaries, trust=self._trust)
        )

    async def _per_batch(
        self,
        message_ids: list[str],
        step: Callable[[Pop3Session, dict[str, str]], dict[str, T]],
    ) -> dict[str, T]:
        """``step`` over the messages of ``message_ids`` this adapter
        knows, in one session per batch, so a long first sync never holds
        the mailbox for long."""
        wanted = _wanted(message_ids)
        found: dict[str, T] = {}
        for uids in batched(list(wanted), HEADER_BATCH):
            batch = {uid: wanted[uid] for uid in uids}
            found.update(await self._run(partial(_in_session, step, batch)))
        return found

    async def abilities(self) -> Abilities:
        """Deleting for good, with an SMTP server sending, which names the
        recipients it refused at once, and with the name of the receiving
        server the sender check. Nothing else: POP3 keeps no flags, folders
        or copies."""
        found = {Capability.PURGE}
        if self._smtp is not None:
            found |= {Capability.SEND, Capability.REFUSED}
        if self._trust is not None:
            found.add(Capability.SENDER_CHECK)
        return Abilities.of(found)

    async def verify(self) -> None:
        await self._in_thread(lambda: self._verified(self._session, self._check))

    async def close(self) -> None:
        await self._in_thread(lambda: self._closed(self._session))

    # --- plumbing ---------------------------------------------------------------

    async def _run(self, operation: Callable[[Pop3Session], T]) -> T:
        return await self._retrying(lambda session, _retried: operation(session))

    async def _retrying(
        self, operation: Callable[[Pop3Session, bool], T], commit: bool = False
    ) -> T:
        """One step in a session of its own, retried by the guard while the
        server is unreachable. ``operation`` learns whether this is a retry,
        so that finding its work done counts as done. With ``commit`` the
        session ends with QUIT, which makes deletions take effect."""
        step = partial(self._step, self._counting(operation), commit)
        return await self._in_thread(lambda: self._attempted(self._session, step))

    def _step(self, operation: Callable[[Pop3Session], T], commit: bool) -> T:
        session = self._session
        # A session sees the mailbox as at its login: never an old one.
        session.logout()
        self._login(session)
        try:
            result = operation(session)
            if commit:
                session.commit()
        finally:
            session.logout()
        return result

    def _check(self) -> None:
        """The login, and the unique ids: a server without UIDL is refused
        here, at the start."""
        self._login(self._session)
        try:
            _unique_ids(self._session)
        finally:
            self._session.logout()


# --- the steps, each in one session ------------------------------------------


def _unique_ids(session: Pop3Session) -> list[str]:
    return [uid for _, uid in session.unique_ids()]


def _numbers(session: Pop3Session) -> dict[str, int]:
    """The message number of each unique id in this session."""
    return {uid: number for number, uid in session.unique_ids()}


def _authserv_ids(session: Pop3Session, limit: int) -> list[list[str | None]]:
    """The receiving servers' names in the newest ``limit`` mails, from
    their headers alone."""
    newest = list(reversed(session.unique_ids()))[:limit]
    return [
        convert.server_names(parse.ParsedMessage(session.headers(number)))
        for number, _ in newest
    ]


def _list(
    session: Pop3Session,
    limit: int,
    start: After | None,
    trust: authentication.Trust | None,
) -> Page[MessageSummary]:
    """Newest first: the highest message numbers are the latest to arrive."""
    newest = list(reversed(session.unique_ids()))
    position = 0
    if start is not None:
        positions = {u: i for i, (_, u) in enumerate(newest)}
        # After the cursor's message. If it is gone since, the next one has
        # moved up to its place.
        last = positions.get(start.last)
        position = last + 1 if last is not None else start.position
    page = newest[position : position + limit]
    items = [
        mappers.summary(parse.ParsedMessage(session.headers(number)), uid, trust)
        for number, uid in page
    ]
    more = position + limit < len(newest)
    return Page[MessageSummary](
        items=items,
        next_cursor=mappers.cursor(page[-1][1], position + len(page) - 1)
        if more and page
        else None,
    )


def _message(session: Pop3Session, uid: str, message_id: str) -> bytes:
    number = _numbers(session).get(uid)
    if number is None:
        raise missing_message(message_id)
    return session.message(number)


def _wanted(message_ids: list[str]) -> dict[str, str]:
    """The id of each message by its unique id at the server."""
    wanted = {}
    for message_id in message_ids:
        try:
            wanted[mappers.unique_id(message_id)] = message_id
        except MailboxServiceError:
            continue  # no id of this adapter: left out, as one that is gone
    return wanted


def _summaries(
    session: Pop3Session, wanted: dict[str, str], trust: authentication.Trust | None
) -> dict[str, MessageSummary]:
    """The summary of each wanted message that is there."""
    return {
        wanted[uid]: mappers.summary(
            parse.ParsedMessage(session.headers(number)), uid, trust
        )
        for uid, number in _numbers(session).items()
        if uid in wanted
    }


def _in_session(
    step: Callable[[Pop3Session, dict[str, str]], dict[str, T]],
    wanted: dict[str, str],
    session: Pop3Session,
) -> dict[str, T]:
    return step(session, wanted)


def _thread_headers(
    session: Pop3Session, wanted: dict[str, str]
) -> dict[str, ThreadHeaders]:
    """The headers of each wanted message that is there."""
    found: dict[str, ThreadHeaders] = {}
    for uid, number in _numbers(session).items():
        if uid in wanted:
            parsed = parse.ParsedMessage(session.headers(number))
            found[wanted[uid]] = parsed.thread_headers
    return found


def _delete(
    session: Pop3Session, wanted: dict[str, str], retried: bool
) -> dict[str, MessageSummary | None | MailboxServiceError]:
    """Mark each wanted message deleted. They go when the session ends with
    QUIT. On a retry a message that is gone counts as deleted: the first
    try may have ended its session before the connection dropped."""
    numbers = _numbers(session)
    results: dict[str, MessageSummary | None | MailboxServiceError] = {}
    for message_id, uid in wanted.items():
        number = numbers.get(uid)
        if number is None:
            results[message_id] = None if retried else missing_message(message_id)
            continue
        session.delete(number)
        results[message_id] = None
    return results
