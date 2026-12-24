"""A message's bytes, parsed. The only module that imports ``imap_tools``.

imap-tools is used here for its mail parser only: dates and the names of
files. It speaks no protocol here: the bytes come from IMAP, POP3 or
anywhere else. Headers, addresses and bodies are read here, so that no
word a stranger wrote makes a message or a list unreadable (``decode``),
and that a part labelled with a Western single-byte charset whose bytes
are UTF-8 reads as UTF-8.
``ParsedMessage`` answers in this project's types, so replacing the parser,
e.g. with the standard library's ``email``, rewrites this module and
nothing else.
"""

from __future__ import annotations

import codecs
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from email.header import Header
from email.message import Message as MimePart
from email.parser import BytesHeaderParser, FeedParser
from email.utils import getaddresses, parsedate_to_datetime
from functools import cached_property

from imap_tools import MailMessage
from imap_tools.message import MailAttachment
from imap_tools.utils import replace_html_ct_charset

from benethos_mailbox_common.values import text

from ...common.hosts import ascii_host
from ...common.media import media_type
from ...errors import BadRequestError
from ..models import Address
from . import fields, parts
from .decode import decoded, header_text, unfolded, writable
from .fields import (
    ThreadHeaders,
    thread_headers,
)


@dataclass(frozen=True, slots=True)
class ParsedAttachment:
    filename: str | None
    content_type: str
    size: int
    inline: bool
    # Read when it is asked for: a mail attached to a mail holds all that
    # is attached to it once more.
    part: MimePart = field(repr=False)
    # Set when the body refers to the part, e.g. an image in the HTML.
    content_id: str | None = None
    # "attachment", "inline" or "" when the part names none.
    disposition: str = ""
    # The charset the part names, for a text in another than UTF-8.
    charset: str | None = None

    @property
    def payload(self) -> bytes:
        """The content, decoded. Refused where it cannot be written: an
        empty file in its place would say that there was nothing."""
        found = parts.payload(self.part)
        if found is None:
            raise BadRequestError(
                "the mail attached cannot be read: its parts are nested too "
                "deep or are no mail"
            )
        return found

    @property
    def attached(self) -> bool:
        """Whether a person sees it as an attachment: not a part the body
        shows in its place, such as an image in the HTML. A file a client
        marked inline, as Apple Mail does with a PDF, is one."""
        return attached(self.content_id, self.disposition)


@dataclass(frozen=True, slots=True)
class PartShape:
    """A part of a message without its content, as IMAP's BODYSTRUCTURE,
    Gmail's parts or JMAP's attachments describe it. ``content_type`` in
    lower case, ``disposition`` "attachment", "inline" or ""."""

    content_type: str
    filename: str | None = None
    disposition: str = ""
    content_id: str | None = None


def attached(content_id: str | None, disposition: str) -> bool:
    """The rule of a real attachment (UNIFORM 6.10): a part the body does
    not name by its Content-ID, or one marked as an attachment."""
    return content_id is None or disposition == "attachment"


def has_attachments(parts: Iterable[PartShape]) -> bool:
    """Whether a person sees one of the parts as an attachment, counted
    as ``ParsedMessage.attachments`` and ``attached`` count them in a
    whole message: a part with a name, a Content-ID or a message inside,
    or marked as an attachment, not the text of the body."""
    for part in parts:
        listed = (
            part.content_id
            or part.filename
            or part.content_type == "message/rfc822"
            or part.disposition == "attachment"
        )
        if not listed or _is_text_body(
            part.content_type, part.filename, part.disposition
        ):
            continue
        if attached(part.content_id, part.disposition):
            return True
    return False


# How much of a mail the parser is handed at a time, as much as the
# library takes itself from a file.
PIECE = 8192


def read_mail(raw: bytes, piece: int = PIECE) -> MailMessage:
    """``raw`` as imap-tools reads it, by the parser and the policy it
    takes, but handed over in pieces. The library makes a text of the whole
    mail first and holds that with four bytes a character: a mail with a
    file of 20 MiB took 209 MiB beside its own bytes, and takes 72 so."""
    parser = FeedParser()
    for start in range(0, len(raw), piece):
        part = raw[start : start + piece]
        parser.feed(part.decode("ascii", "surrogateescape"))
    found = MailMessage.from_bytes(b"")
    found.obj = parser.close()
    return found


class ParsedMessage:
    """What the message itself says: headers, addresses, date, bodies and
    attachments. What only a protocol knows (ids, folders, flags) an
    adapter adds."""

    def __init__(self, raw: bytes) -> None:
        try:
            self._parsed = read_mail(raw)
        except RecursionError:
            # Containers in containers by the hundreds: the headers alone.
            head = raw.replace(b"\r\n", b"\n").partition(b"\n\n")[0]
            self._parsed = read_mail(head + b"\n\n")

    @cached_property
    def subject(self) -> str | None:
        raw = self._parsed.obj["subject"]
        return (header_text(raw) if raw is not None else "") or None

    @cached_property
    def sender(self) -> Address | None:
        """The first one ``From`` names. None where that one has no
        address."""
        raw = self._parsed.obj["from"]
        named = _named([raw] if raw is not None else [])
        return fields.address(*named[0]) if named else None

    @cached_property
    def to(self) -> list[Address]:
        return self._addresses("to")

    @cached_property
    def cc(self) -> list[Address]:
        return self._addresses("cc")

    @cached_property
    def bcc(self) -> list[Address]:
        return self._addresses("bcc")

    @cached_property
    def reply_to(self) -> list[Address]:
        return self._addresses("reply-to")

    def _addresses(self, header: str) -> list[Address]:
        named = _named(self._parsed.obj.get_all(header, []))
        found = (fields.address(email, name) for email, name in named)
        return [address for address in found if address is not None]

    @property
    def date(self) -> datetime | None:
        value = self._parsed.date
        # imap-tools answers an unparsable Date header with 1900-01-01.
        if value is None or value.year <= 1900:
            return None
        # A Date header without a zone is taken as UTC, so every date has one.
        return value if value.tzinfo is not None else value.replace(tzinfo=UTC)

    @cached_property
    def headers(self) -> dict[str, str]:
        """Each header's first value, by its lowercased name."""
        found: dict[str, str] = {}
        for name, values in self._parsed.headers.items():
            first = values[0] if isinstance(values, tuple | list) else values
            if first:
                found.setdefault(name.lower(), writable(str(first)).strip())
        return found

    def header(self, name: str) -> str | None:
        return self.headers.get(name.lower())

    def all_headers(self, name: str) -> list[str]:
        """Every value of the header ``name``, in their order, as the
        message writes them (``_raw_values``)."""
        return _raw_values(self._parsed.obj, name)

    @property
    def sole_sender(self) -> str | None:
        """The address in ``From`` when it names exactly one and it is the
        one ``sender`` shows, else None (``sole_address``)."""
        shown = self.sender
        return sole_address(self.all_headers("from"), shown.email if shown else None)

    @property
    def received(self) -> datetime | None:
        """The time of the topmost ``Received`` header: when the last server
        took the message in. None without one, or where it cannot be read."""
        value = self.header("received")
        if not value or ";" not in value:
            return None
        try:
            when = parsedate_to_datetime(" ".join(value.rsplit(";", 1)[1].split()))
        except (TypeError, ValueError, IndexError):
            return None
        return when if when.tzinfo is not None else when.replace(tzinfo=UTC)

    @property
    def message_id(self) -> str | None:
        return self.thread_headers.message_id

    @property
    def in_reply_to(self) -> str | None:
        """The first id In-Reply-To names: a folded header comes unfolded."""
        return self.thread_headers.in_reply_to

    @property
    def references(self) -> list[str]:
        """The ids References names, oldest first."""
        return list(self.thread_headers.references)

    @property
    def thread_headers(self) -> ThreadHeaders:
        return thread_headers(self.header)

    @property
    def content_type(self) -> str:
        return (self.header("content-type") or "").lower()

    @cached_property
    def text(self) -> str | None:
        return "".join(_bodies(self._parsed, ("text/plain", "text/"))) or None

    @cached_property
    def html(self) -> str | None:
        found = _bodies(self._parsed, ("text/html",))
        return "".join(replace_html_ct_charset(h, "utf-8") for h in found) or None

    @cached_property
    def attachments(self) -> list[ParsedAttachment]:
        """Every part with a name, a Content-ID or a mail inside, or marked
        as an attachment, but the text of the body. Exchange gives the body
        a Content-ID when files are added to a draft one by one."""
        sizes = parts.Sizes()
        return [
            found
            for part in parts.walked(self._parsed.obj)
            if (found := _attachment(part, sizes)) is not None
        ]


def _attachment(part: MimePart, sizes: parts.Sizes) -> ParsedAttachment | None:
    content_type = part.get_content_type()
    if part.get_content_maintype() == "multipart":
        return None
    # On one line: an encoded name may hold breaks, and a client shows it
    # or makes a file of it.
    named = text.joined(_file_name(part) or "") or None
    disposition = _disposition(part)
    if part.get("Content-ID") is None and named is None:
        if content_type != "message/rfc822" and disposition != "attachment":
            return None
    if _is_text_body(content_type, named, disposition):
        return None
    return ParsedAttachment(
        filename=named,
        content_type=media_type(content_type),
        size=sizes.of(part),
        inline=disposition == "inline",
        part=part,
        content_id=_content_id(part) or None,
        disposition=disposition,
        charset=_charset(part),
    )


# Charsets of one byte per character that senders name for text they
# wrote in UTF-8, by the name Python's codecs give them. Every byte is
# valid in them, so a wrong label shows nowhere but in the text.
_MISLABELLED = frozenset({"ascii", "cp1252", "iso8859-1", "iso8859-15"})


def _bodies(parsed: MailMessage, types: tuple[str, ...]) -> list[str]:
    """Each part of the body of one of ``types``, decoded, in the order
    and by the rule of imap-tools: not a container, without a name. Nor
    one marked as an attachment, which is listed as one."""
    return [
        _decoded(parts.content(part), _charset(part))
        for part in parts.walked(parsed.obj)
        if part.get_content_type() in types
        and not _file_name(part)
        and _disposition(part) != "attachment"
    ]


def _disposition(part: MimePart) -> str:
    """ "attachment", "inline" or "" when the part names none."""
    return (part.get_content_disposition() or "").lower()


def _charset(part: MimePart) -> str | None:
    """The charset a part names, None where its name cannot be read."""
    try:
        return part.get_content_charset()
    except parts.UNREADABLE:
        return None


def _file_name(part: MimePart) -> str | None:
    """The name a part gives itself, None without one."""
    try:
        if part.get_filename() is None:
            return None
        return writable(unfolded(MailAttachment(part).filename))
    except parts.UNREADABLE:
        # A charset that names no text, or a word that cannot be decoded:
        # the name as it is written.
        found = part.get_param("filename", None, "content-disposition")
        found = found if found is not None else part.get_param("name")
        return writable(str(found[2] if isinstance(found, tuple) else found))


def _content_id(part: MimePart) -> str:
    raw = part.get("Content-ID")
    return header_text(raw).lstrip("<").rstrip(">") if raw is not None else ""


def _decoded(payload: bytes, charset: str | None) -> str:
    """The text of a part's bytes in its charset. Bytes beyond ASCII that
    are valid UTF-8 under the label of a Western single-byte charset are
    UTF-8: text really written in such a charset is almost never valid
    UTF-8, as a lone byte for an umlaut is not."""
    if charset and not payload.isascii() and _single_byte(charset):
        try:
            return payload.decode("utf-8")
        except UnicodeDecodeError:
            pass
    return decoded(payload, charset)


def _single_byte(charset: str) -> bool:
    try:
        return codecs.lookup(charset).name in _MISLABELLED
    except (LookupError, ValueError):
        return False


def _is_text_body(content_type: str, filename: str | None, disposition: str) -> bool:
    return (
        content_type in ("text/plain", "text/html")
        and not filename
        and disposition != "attachment"
    )


def thread_headers_of(block: bytes) -> ThreadHeaders:
    """The thread headers of a block of header lines alone, such as an IMAP
    server answers for ``BODY[HEADER.FIELDS (...)]``, read as a whole
    message reads them."""
    found = BytesHeaderParser().parsebytes(block)
    return thread_headers(lambda name: next(iter(_raw_values(found, name)), None))


def from_headers(headers: Iterable[tuple[str, str]]) -> ParsedMessage:
    """Headers alone, as an API hands them out decoded (Gmail's
    metadata), parsed as a message without a body. Text beyond ASCII is
    written raw in UTF-8 (RFC 6532), which the parser reads as it reads
    a message of SMTPUTF8: an address beyond ASCII has no other form."""
    lines = [f"{name}: {' '.join(value.split())}" for name, value in headers]
    return ParsedMessage(("\r\n".join(lines) + "\r\n\r\n").encode("utf-8"))


def sole_address(values: list[str], shown: str | None) -> str | None:
    """The address the values of a ``From`` header name when they name
    exactly one and it is ``shown``, the sender a reader sees, else None:
    a header read two ways is judged by neither."""
    found = [address for _, address in getaddresses(values) if address]
    if len(found) != 1 or shown is None:
        return None
    judged = _comparable(found[0])
    if judged is None or judged != _comparable(shown):
        return None
    return found[0]


def _comparable(address: str) -> str | None:
    """``address`` in lower case with its domain in ASCII, None where the
    domain cannot be written so."""
    local, _, domain = address.rpartition("@")
    written = ascii_host(domain)
    return f"{local.lower()}@{written}" if written is not None else None


def _raw_values(message: MimePart, name: str) -> list[str]:
    """Every value of the header ``name``, in their order. Raw UTF-8
    (RFC 6532) reads as UTF-8: the parser keeps such bytes as surrogates,
    which ``get_all`` would hand on as a ``Header`` that reads as
    replacement characters."""
    wanted = name.lower()
    return [
        writable(str(value))
        for key, value in message.raw_items()
        if key.lower() == wanted
    ]


def _named(values: Iterable[str | Header]) -> list[tuple[str, str]]:
    """Address and name of each the values of an address header name. A
    word without an ``@`` is the name of one without an address."""
    lines = [unfolded(v) if isinstance(v, str) else header_text(v) for v in values]
    found = []
    for line in lines:
        printable = "".join(c for c in line if c.isprintable())
        for raw_name, raw_email in getaddresses([printable]):
            name, email = header_text(raw_name).strip(), raw_email.strip()
            if name or email:
                has_address = "@" in email
                found.append(
                    (
                        email if has_address else "",
                        name or ("" if has_address else email),
                    )
                )
    return found
