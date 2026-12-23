"""What an IMAP session hands out and takes: folders as the server lists
them, fetched messages, search keys, and the limits."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime

from ....common import mail_sizes
from ...mail import parse
from ..transport import refuse_line_ends

DEFAULT_PORTS = {"tls": 993, "starttls": 143}

# A whole message larger than this is refused.
MAX_MESSAGE_BYTES = mail_sizes.MESSAGE_BYTES
# Headers beyond this are cut off: a list reads many at once.
MAX_HEADER_BYTES = 256 * 1024
# What the server may send in answer to one call, whatever was asked: the
# largest message, or the headers of the longest list, with room to spare.
MAX_ANSWER_BYTES = 2 * MAX_MESSAGE_BYTES


def command_folder(name: str) -> str:
    """``name`` as it goes into a command. No server's folder holds CR, LF
    or NUL. A name that does comes from a forged id and would end the
    command and start another, which imaplib refuses only from Python
    3.14."""
    refuse_line_ends(name, what="the folder name")
    return name


@dataclass(frozen=True, slots=True)
class RawFolder:
    name: str
    delimiter: str | None
    flags: tuple[str, ...]
    subscribed: bool | None = None  # None: not asked


@dataclass(frozen=True)
class FolderState:
    """A folder's state, read without selecting it. The first three change
    whenever a message arrives or leaves, ``highest_modseq`` also when
    flags change (CONDSTORE, RFC 7162). None where not asked or not
    reported."""

    uidvalidity: int
    uidnext: int
    messages: int
    highest_modseq: int | None


@dataclass(frozen=True, slots=True)
class Namespace:
    """Where top-level folders of the user go (RFC 2342), e.g. ``INBOX.``
    on servers that keep all folders below the inbox, and its delimiter."""

    prefix: str
    delimiter: str | None


@dataclass(frozen=True)
class Selected:
    """A folder selected read-write: its UIDVALIDITY and the flags the
    server keeps (``PERMANENTFLAGS``). ``\\*`` means any keyword. None where
    the server named none, which means every flag, and empty where it keeps
    no flag at all (RFC 3501 7.1)."""

    uidvalidity: int
    permanent_flags: frozenset[str] | None


class FetchedMessage(parse.ParsedMessage):
    """A fetched message: UID, flags and when it was received as the server
    reported them, the rest parsed from the fetched bytes."""

    def __init__(
        self,
        uid: int,
        flags: tuple[str, ...],
        raw: bytes,
        received: datetime | None = None,
        parts: tuple[parse.PartShape, ...] | None = None,
    ) -> None:
        super().__init__(raw)
        self.uid = str(uid)
        self.flags = flags
        self.internal_date = received
        # Of a list, where only the headers were read: what BODYSTRUCTURE
        # said of the parts.
        self.parts = parts


@dataclass(frozen=True, slots=True)
class SearchCriteria:
    """IMAP SEARCH keys (RFC 3501 6.4.4). Fields left out do not narrow."""

    text: str | None = None  # TEXT: headers and body
    sender: str | None = None  # FROM
    to: str | None = None  # TO
    subject: str | None = None  # SUBJECT
    since: date | None = None  # SINCE: on or after this day
    before: date | None = None  # BEFORE: before this day
    unread: bool | None = None  # UNSEEN or SEEN
    flagged: bool | None = None  # FLAGGED or UNFLAGGED
    # Content-Type multipart/mixed, as has_attachments reads it in a summary.
    mixed: bool | None = None
    before_uid: int | None = None
