"""A mail made ready to go out: a stored draft without what it kept for
itself alone, the Bcc recipients for a provider that reads them from the
message, the attachments apart for one that takes them one by one.
``compose`` makes the message itself.
"""

from __future__ import annotations

import base64
import re
from dataclasses import dataclass
from datetime import datetime
from email import message_from_bytes
from email.message import EmailMessage
from email.message import Message as MimePart
from email.parser import BytesHeaderParser
from email.policy import SMTP, EmailPolicy, default
from email.utils import getaddresses
from typing import TYPE_CHECKING

from ...errors import BadRequestError
from .compose import REFERENCE_HEADER, UNWRITABLE, dated
from .fields import ascii_domain
from .fields import message_id as one_message_id
from .parts import content

# Why a mail the library cannot write anew does not go out.
UNSENDABLE = "this draft cannot be sent as it is stored"


# A line break of a folded header, whose value goes on after it.
_FOLD = re.compile(r"[\r\n]+")
# What some versions of the library take for a line break as well.
_LINE_ENDS = re.compile("[\x85\u2028\u2029]")
# The headers that name addresses.
_ADDRESSING = ("from", "sender", "reply-to", "to", "cc", "bcc")


if TYPE_CHECKING:
    _Policy = EmailPolicy[EmailMessage]
else:
    _Policy = EmailPolicy  # the library takes no type here


class _AsWritten(_Policy):
    """``SMTP`` for a mail read to be written anew. A header may hold raw
    UTF-8 (RFC 6532), as ``compose`` writes a mail for SMTPUTF8. The
    library reads it as bytes of no known charset, and would write them as
    encoded words nobody can read. Here it is the text it stands for. Raw
    bytes that are no UTF-8 stay what the library makes of them."""

    def header_source_parse(self, sourcelines: list[str]) -> tuple[str, str]:
        name, value = super().header_source_parse(sourcelines)
        if value.isascii():
            return name, value
        try:
            found = value.encode("ascii", "surrogateescape").decode("utf-8")
        except UnicodeError:
            return name, value
        if _LINE_ENDS.search(found):
            return name, value
        return name, self.header_factory(name, _FOLD.sub("", found))


def _read(raw: bytes) -> EmailMessage:
    return message_from_bytes(raw, policy=_AsWritten(linesep=SMTP.linesep))


def _written(mail: EmailMessage, *, utf8: bool) -> bytes:
    return mail.as_bytes(policy=_AsWritten(linesep=SMTP.linesep, utf8=utf8))


def _needs_utf8(mail: EmailMessage) -> bool:
    """Whether the headers of ``mail``, as it was read, go raw. Decided as
    ``compose.message`` decides it: an address with a local part beyond
    ASCII has no other form. Only one written raw is one."""
    return any(
        not address.username.isascii()
        for name, value in mail.raw_items()
        if name.lower() in _ADDRESSING
        # A header made by ``_AsWritten``, the others are plain text.
        for address in getattr(value, "addresses", ())
    )


@dataclass(frozen=True, slots=True)
class Outgoing:
    """A stored draft made ready to send."""

    raw: bytes
    recipients: list[str]  # To, Cc and Bcc, each once
    reference: str | None  # what the draft kept, e.g. ``reply msg_...``
    message_id: str


def outgoing(draft: bytes, date: datetime, message_id: str) -> Outgoing:
    """``draft`` dated ``date``, without its Bcc and reference headers.
    ``message_id`` is used where the draft has none, as one another mail
    client made may lack it. A draft that cannot be written anew is
    refused, never a failure of the service."""
    try:
        return _made_ready(draft, date, message_id)
    except UNWRITABLE:
        raise BadRequestError(UNSENDABLE) from None


def _made_ready(draft: bytes, date: datetime, message_id: str) -> Outgoing:
    mail = _read(draft)
    utf8 = _needs_utf8(mail)
    recipients = list(dict.fromkeys(_addressed(mail)))
    reference = mail.get(REFERENCE_HEADER)
    del mail["Bcc"]
    del mail[REFERENCE_HEADER]
    del mail["Date"]
    mail["Date"] = dated(date)
    kept = one_message_id(mail.get("Message-ID"))
    if kept is None:
        # One without an id in it, or with several, may be there.
        del mail["Message-ID"]
        mail["Message-ID"] = message_id
    return Outgoing(
        _written(mail, utf8=utf8),
        recipients,
        str(reference) if reference else None,
        kept or message_id,
    )


def _addressed(mail: MimePart) -> list[str]:
    """The addresses To, Cc and Bcc name, in their order."""
    fields = [str(v) for name in ("To", "Cc", "Bcc") for v in mail.get_all(name, [])]
    return [address for _, address in getaddresses(fields) if address]


def with_bcc(raw: bytes, recipients: list[str]) -> bytes:
    """``raw`` with a Bcc header for the recipients no header names, for a
    provider that reads the recipients from the message itself."""
    head, separator, body = raw.partition(b"\r\n\r\n")
    headers = BytesHeaderParser(policy=default).parsebytes(head + separator)
    named = {_compared(address) for address in _addressed(headers)}
    hidden = [ascii_domain(r) for r in recipients if _compared(r) not in named]
    if not hidden:
        return raw
    return head + b"\r\nBcc: " + ", ".join(hidden).encode() + separator + body


def _compared(address: str) -> str:
    """``address`` as a header and the envelope compare: the domain in
    ASCII, the local part without the quotes a header may need."""
    local, _, domain = ascii_domain(address).rpartition("@")
    if len(local) > 1 and local[0] == local[-1] == '"':
        local = re.sub(r"\\(.)", r"\1", local[1:-1])
    return f"{local}@{domain}".lower()


@dataclass(frozen=True, slots=True)
class Attached:
    """A part attached to a message, as a provider takes it on its own."""

    filename: str | None
    content_type: str
    data: bytes
    content_id: str | None
    inline: bool


@dataclass(frozen=True, slots=True)
class Detached:
    """A message without the parts attached to it, and those parts."""

    message: bytes
    attachments: tuple[Attached, ...] = ()


def without_attachments(raw: bytes) -> Detached:
    """``raw`` without the parts attached to it, and those parts, for a
    provider that takes a large message's attachments one by one. The
    headers and the body stay as they are. A body left alone in its
    ``multipart/mixed`` takes the container's place, as a message
    without attachments has it. A mail that cannot be written anew is
    refused."""
    try:
        return _files_apart(raw)
    except UNWRITABLE:
        raise BadRequestError(UNSENDABLE) from None


def _files_apart(raw: bytes) -> Detached:
    mail = _read(raw)
    if not mail.is_multipart():
        return Detached(raw)
    parts = list(mail.iter_attachments())
    if not parts:
        return Detached(raw)
    taken = {id(part) for part in parts}
    kept: list[MimePart] = [p for p in mail.iter_parts() if id(p) not in taken]
    if len(kept) == 1:
        _take_place(mail, kept[0])
    else:
        payload: list[MimePart | str] = list(kept)
        mail.set_payload(payload)
    return Detached(
        _written(mail, utf8=_needs_utf8(mail)), tuple(_attached(part) for part in parts)
    )


def _take_place(mail: EmailMessage, body: MimePart) -> None:
    """``body`` as the whole of ``mail``: its content headers and payload
    in place of the container's. A text of 8 bits a character goes in
    base64: read out of its part it is no longer what was written."""
    for name in {n for n in mail.keys() if n.lower().startswith("content-")}:
        del mail[name]
    for name, value in body.items():
        if name.lower().startswith("content-"):
            mail[name] = value
    payload = body.get_payload()
    if isinstance(payload, str) and not payload.isascii():
        del mail["Content-Transfer-Encoding"]
        mail["Content-Transfer-Encoding"] = "base64"
        payload = base64.encodebytes(content(body)).decode("ascii")
    mail.set_payload(payload)


def _attached(part: EmailMessage) -> Attached:
    found: object
    if part.get_content_type() == "message/rfc822":
        # A forwarded mail: its bytes as they are, not decoded.
        inner = part.get_payload(0)
        found = inner.as_bytes() if isinstance(inner, EmailMessage) else b""
    else:
        found = part.get_payload(decode=True)
    return Attached(
        filename=part.get_filename(),
        content_type=part.get_content_type(),
        data=found if isinstance(found, bytes) else b"",
        content_id=part["Content-ID"],
        inline=part.get_content_disposition() == "inline",
    )
