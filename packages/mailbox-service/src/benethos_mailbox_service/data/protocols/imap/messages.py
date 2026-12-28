"""The messages of the selected folder: searched, fetched, flagged, moved,
stored and deleted. Nothing here sets ``\\Seen`` by reading."""

from __future__ import annotations

import re
from datetime import datetime
from typing import TYPE_CHECKING, Any

from imapclient import literal

from ....common.chunks import batched
from ....common.clock import utc_now
from ....errors import BadRequestError, NotSupportedError, ProviderError
from ...mail import ThreadHeaders, parse
from ..transport import text
from .responses import (
    capabilities,
    flags,
    new_uids,
    part,
    received,
    structure,
    translated,
    with_code,
)
from .values import (
    MAX_HEADER_BYTES,
    FetchedMessage,
    SearchCriteria,
    command_folder,
)

if TYPE_CHECKING:
    from .session import ImapSession

_HEADER = f"BODY.PEEK[HEADER]<0.{MAX_HEADER_BYTES}>"
_THREAD_HEADERS = "BODY.PEEK[HEADER.FIELDS (MESSAGE-ID IN-REPLY-TO REFERENCES)]"
# Control characters, not allowed in a search text.
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")
# UIDs per FETCH ... (CHANGEDSINCE n). A command line of a few kilobytes
# stays within what servers accept.
_CHANGED_BATCH = 500


class Messages:
    def __init__(self, session: ImapSession, max_bytes: int) -> None:
        self._session = session
        self._max_bytes = max_bytes

    # --- finding --------------------------------------------------------------------

    def search(self, criteria: SearchCriteria) -> list[int]:
        """UIDs in the selected folder, ascending."""
        texts = (criteria.text, criteria.sender, criteria.to, criteria.subject)
        charset = "UTF-8" if any(v and not v.isascii() for v in texts) else None
        query = _query(criteria, charset)
        if query is None:
            return []
        with translated():
            found = self._session.client().search(query or "ALL", charset)
        return sorted(int(u) for u in found)

    def search_message_id(self, header: str) -> list[int]:
        """UIDs in the selected folder with this ``Message-ID``, sent as a
        literal like a search text."""
        with translated():
            found = self._session.client().search(
                ["HEADER", "Message-ID", _value(header, None)]
            )
        return sorted(int(u) for u in found)

    def changed_since(self, uids: list[int], modseq: int) -> list[int]:
        """Those of ``uids`` in the selected folder whose flags changed after
        ``modseq`` (CONDSTORE, RFC 7162). Reads flags only, in batches, so
        a command line stays short."""
        changed: list[int] = []
        with translated():
            client = self._session.client()
            for batch in batched(uids, _CHANGED_BATCH):
                found = client.fetch(
                    batch, ["FLAGS"], modifiers=[f"CHANGEDSINCE {modseq}"]
                )
                changed += [int(uid) for uid in found]
        return sorted(changed)

    # --- fetching -------------------------------------------------------------------

    def fetch_headers(self, uids: list[int]) -> list[FetchedMessage]:
        """Flags and headers. Never sets ``\\Seen``. Where the structure of
        a message is nested deeper than the library reads, it reads none of
        the answer: the same is asked again without the structures."""
        items = ["FLAGS", "INTERNALDATE", _HEADER]
        try:
            found = self._fetch(uids, [*items, "BODYSTRUCTURE"])
        except RecursionError:
            found = self._fetch(uids, items)
        return [
            FetchedMessage(
                uid,
                flags(data),
                part(data, b"BODY[HEADER]"),
                received(data),
                structure(data),
            )
            for uid, data in found.items()
        ]

    def fetch_dates(self, uids: list[int]) -> dict[int, datetime | None]:
        """When each message arrived (INTERNALDATE), nothing else."""
        return {
            uid: received(data)
            for uid, data in self._fetch(uids, ["INTERNALDATE"]).items()
        }

    def fetch_message(self, uid: int) -> FetchedMessage | None:
        found = self._fetch([uid], ["FLAGS", "INTERNALDATE", self._whole()]).get(uid)
        if found is None:
            return None
        return FetchedMessage(
            uid, flags(found), self._body(uid, found), received(found)
        )

    def fetch_raw(self, uid: int) -> bytes | None:
        found = self._fetch([uid], [self._whole()]).get(uid)
        return self._body(uid, found) if found is not None else None

    def fetch_thread_headers(self, uids: list[int]) -> dict[int, ThreadHeaders]:
        """The ``Message-ID``, ``In-Reply-To`` and ``References`` of each UID
        in the selected folder. Reads only those headers and never sets
        ``\\Seen``."""
        return {
            uid: parse.thread_headers_of(part(data, b"BODY[HEADER.FIELDS"))
            for uid, data in self._fetch(uids, [_THREAD_HEADERS]).items()
        }

    def _whole(self) -> str:
        """One byte more than allowed, so a message too large shows."""
        return f"BODY.PEEK[]<0.{self._max_bytes + 1}>"

    def _body(self, uid: int, data: dict[bytes, Any]) -> bytes:
        body = part(data, b"BODY[]")
        if len(body) > self._max_bytes:
            raise ProviderError(f"message {uid} is larger than {self._max_bytes} bytes")
        return body

    def _fetch(self, uids: list[int], items: list[str]) -> dict[int, dict[bytes, Any]]:
        if not uids:
            return {}
        with translated():
            found = self._session.client().fetch(uids, items)
        # An answer nobody asked for, such as another client's change, may
        # come without a UID. The library files it under its sequence
        # number, which as a UID is another message.
        asked = set(uids)
        return {int(uid): data for uid, data in found.items() if int(uid) in asked}

    # --- changing -------------------------------------------------------------------

    def store_flags(self, uids: list[int], add: list[str], remove: list[str]) -> None:
        """Set and clear the same flags on messages of the selected folder."""
        with translated():
            client = self._session.client()
            if add:
                client.add_flags(uids, add, silent=True)
            if remove:
                client.remove_flags(uids, remove, silent=True)

    def move(self, uids: list[int], target: str) -> dict[int, int]:
        """Move messages of the selected folder into ``target`` with one
        command. Returns their UIDs there, as far as the server reports them
        (``COPYUID``, RFC 4315). Needs ``MOVE``, or ``UIDPLUS`` to copy and
        expunge just these."""
        target = command_folder(target)
        with translated():
            client = self._session.client()
            announced = capabilities(client)
            if "MOVE" in announced:
                reported = with_code(
                    client, "COPYUID", lambda: client.move(uids, target)
                )
            elif "UIDPLUS" in announced:

                def copy_and_expunge() -> Any:
                    answer = client.copy(uids, target)
                    client.add_flags(uids, ["\\Deleted"], silent=True)
                    client.uid_expunge(uids)
                    return answer

                reported = with_code(client, "COPYUID", copy_and_expunge)
            else:
                raise _cannot_move()
        return new_uids(reported, uids)

    def require_move(self) -> None:
        """Refuses before anything changes where ``move`` would: without
        ``MOVE`` and ``UIDPLUS``."""
        with translated():
            announced = capabilities(self._session.client())
        if "MOVE" not in announced and "UIDPLUS" not in announced:
            raise _cannot_move()

    def can_expunge(self) -> bool:
        """Whether one message can be deleted for good (``UIDPLUS``)."""
        with translated():
            return "UIDPLUS" in capabilities(self._session.client())

    def expunge(self, uids: list[int]) -> None:
        """Delete messages of the selected folder for good. Needs
        ``UIDPLUS``: a plain EXPUNGE would take every message marked
        deleted with it, other clients' too."""
        with translated():
            client = self._session.client()
            if not self.can_expunge():
                raise NotSupportedError(
                    "the mail server offers no UIDPLUS: deleting one message "
                    "for good would expunge other deleted messages too"
                )
            client.add_flags(uids, ["\\Deleted"], silent=True)
            client.uid_expunge(uids)

    def append(self, folder: str, raw: bytes, flags: list[str]) -> int | None:
        """Store a message in ``folder``. Returns its UID where the server
        reports it (``APPENDUID``, RFC 4315). A message with a NUL is
        refused: IMAP takes none (RFC 3501, CHAR8)."""
        if b"\x00" in raw:
            raise BadRequestError("a message must not hold a NUL character")
        folder = command_folder(folder)
        with translated():
            client = self._session.client()
            reported = with_code(
                client,
                "APPENDUID",
                lambda: client.append(folder, raw, flags=flags, msg_time=utc_now()),
            )
        for item in reported:
            match = re.search(r"(?:APPENDUID )?\d+ (\d+)", text(item) if item else "")
            if match:
                return int(match.group(1))
        return None


def _query(criteria: SearchCriteria, charset: str | None) -> list[Any] | None:
    """The SEARCH keys of ``criteria``, None when nothing can match."""
    query = _text_keys(criteria, charset)
    if criteria.since is not None:
        query += ["SINCE", criteria.since]
    if criteria.before is not None:
        query += ["BEFORE", criteria.before]
    if criteria.unread is not None:
        query.append("UNSEEN" if criteria.unread else "SEEN")
    if criteria.flagged is not None:
        query.append("FLAGGED" if criteria.flagged else "UNFLAGGED")
    if criteria.mixed is not None:
        mixed = ["HEADER", "Content-Type", "multipart/mixed"]
        query += mixed if criteria.mixed else ["NOT", *mixed]
    if criteria.before_uid is not None:
        # The server leaves out what an earlier page delivered.
        if criteria.before_uid <= 1:
            return None
        query += ["UID", f"1:{criteria.before_uid - 1}"]
    return query


def _text_keys(criteria: SearchCriteria, charset: str | None) -> list[Any]:
    texts = {
        "TEXT": criteria.text,
        "FROM": criteria.sender,
        "TO": criteria.to,
        "SUBJECT": criteria.subject,
    }
    query: list[Any] = []
    for key, value in texts.items():
        if value:
            if _CONTROL.search(value):
                # A literal would carry a line break as data, but the API
                # takes no control character in a search text.
                raise BadRequestError("search text must not hold control characters")
            query += [key, _value(value, charset)]
    return query


def _value(text: str, charset: str | None) -> literal:
    """A value of a SEARCH as a literal: its bytes travel as data, so a
    bracket, a brace or a percent sign in it never shapes the command. The
    library quotes a plain string only where it finds a need, and sends the
    rest bare, a percent sign among it."""
    return literal(text.encode(charset or "ascii"))


def _cannot_move() -> NotSupportedError:
    return NotSupportedError(
        "the mail server offers neither MOVE nor UIDPLUS: moving "
        "would expunge other deleted messages of the folder too"
    )
