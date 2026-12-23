"""An outgoing message as RFC 5322 bytes, with the standard library's
``email``. Translates, decides nothing: who sends, when and under which
Message-ID comes from the caller. A stored draft and a mail made ready
to go out are in ``outbound``.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import UTC, datetime
from email import message_from_bytes
from email.errors import MessageError
from email.headerregistry import Address as HeaderAddress
from email.message import EmailMessage
from email.policy import SMTP, default
from email.utils import format_datetime, make_msgid
from html import escape

from pydantic import ValidationError

from benethos_mailbox_common.mail import addresses, plaintext
from benethos_mailbox_common.values import text

from ..models import (
    Address,
    DraftMessage,
    Message,
    MessageReference,
    OutgoingAttachment,
    Recipient,
)
from .fields import ThreadHeaders, wire_address
from .parse import ParsedMessage

# Where a draft keeps what it answers, e.g. ``reply msg_...``, until it is sent.
REFERENCE_HEADER = "X-Mailbox-Service-Reference"
# A message id of any provider as the API gives it: ours on IMAP and POP3,
# the provider's own on JMAP, Gmail and Microsoft. No space, no free text.
_MESSAGE_ID = re.compile(r"[A-Za-z0-9_+/=-]{1,255}")


def write_reference(reference: MessageReference) -> str:
    """What a draft keeps of its reference until it is sent: the action and
    the original's id, e.g. ``reply msg_...``."""
    return f"{reference.action} {reference.message_id}"


def read_reference(value: str | None) -> MessageReference | None:
    """The reference a draft kept. None for anything else, such as a header
    another mail client changed, or a foreign mail's text in place of an
    id."""
    if not value:
        return None
    action, _, message_id = value.strip().partition(" ")
    if not _MESSAGE_ID.fullmatch(message_id.strip()):
        return None
    try:
        return MessageReference(action=action, message_id=message_id.strip())
    except ValidationError:
        return None


def dated(date: datetime) -> str:
    """``date`` as a Date header writes it, in UTC: +0000 on every machine."""
    return format_datetime(date.astimezone(UTC))


def new_message_id(sender_email: str) -> str:
    """A fresh ``Message-ID`` in the sender's domain, in punycode."""
    return make_msgid(domain=wire_address(sender_email).rpartition("@")[2] or None)


@dataclass(frozen=True, slots=True)
class Extras:
    """What a reply or a forward adds to a message."""

    in_reply_to: str | None = None
    references: tuple[str, ...] = ()
    # The original's attachments, before the message's own.
    attachments: tuple[OutgoingAttachment, ...] = ()
    # The original itself, attached as message/rfc822.
    attached_message: bytes | None = None


# A new message adds nothing. Frozen, so one is shared safely.
NO_EXTRAS = Extras()


def message(
    message: DraftMessage,
    sender: Recipient,
    date: datetime,
    message_id: str,
    extras: Extras = NO_EXTRAS,
    *,
    draft: bool = False,
    reference: str | None = None,
) -> bytes:
    """The message with CRLF line ends, ready for SMTP and IMAP APPEND.
    Bcc recipients appear in no header.

    A ``draft`` keeps its Bcc recipients, and ``reference`` in a header of
    its own. ``outbound.outgoing`` takes both out again before the draft is
    sent."""
    # 7bit: a body beyond ASCII is encoded, since the message is handed to
    # SMTP servers without asking for 8BITMIME. An address with a local
    # part beyond ASCII makes it a message for SMTPUTF8 (RFC 6532), whose
    # headers are UTF-8: an encoded word is not allowed in an address.
    everyone = [sender, *message.to, *message.cc, *message.bcc, *message.reply_to]
    utf8 = any(not wire_address(r.email).isascii() for r in everyone)
    mail = EmailMessage(policy=SMTP.clone(cte_type="7bit", utf8=utf8))
    _headers(mail, message, sender, date, message_id, extras, draft, reference)
    _parts(mail, message, extras)
    return mail.as_bytes()


def _headers(
    mail: EmailMessage,
    message: DraftMessage,
    sender: Recipient,
    date: datetime,
    message_id: str,
    extras: Extras,
    draft: bool,
    reference: str | None,
) -> None:
    mail["From"] = _address(sender)
    # Values that came out of another message, the original of a reply or a
    # forward, are folded onto one line here. What a caller wrote was checked
    # on the way in.
    if message.to:
        mail["To"] = ", ".join(_address(r) for r in message.to)
    if message.cc:
        mail["Cc"] = ", ".join(_address(r) for r in message.cc)
    if draft and message.bcc:
        mail["Bcc"] = ", ".join(_address(r) for r in message.bcc)
    if draft and reference:
        mail[REFERENCE_HEADER] = reference
    if message.reply_to:
        mail["Reply-To"] = ", ".join(_address(r) for r in message.reply_to)
    mail["Subject"] = text.joined(message.subject)
    # RFC 5322 requires both. Without Date clients show no date.
    mail["Date"] = dated(date)
    mail["Message-ID"] = message_id
    if extras.in_reply_to:
        mail["In-Reply-To"] = extras.in_reply_to
    if extras.references:
        mail["References"] = " ".join(extras.references)


def _parts(mail: EmailMessage, message: DraftMessage, extras: Extras) -> None:
    """The text, the HTML, the attachments, the original of a forward."""
    mail.set_content(body_text(message))
    if message.html is not None:
        mail.add_alternative(message.html, subtype="html")
    for file in [*extras.attachments, *message.attachments]:
        maintype, _, subtype = text.joined(file.content_type).partition("/")
        if maintype.lower() in ("message", "multipart"):
            _container(mail, file)
            continue
        mail.add_attachment(
            file.data,
            maintype=maintype,
            subtype=subtype,
            filename=text.joined(file.filename),
        )
    if extras.attached_message is not None:
        # The original without its NULs, as a quoted one (``_without_nul``).
        attached = extras.attached_message.replace(b"\x00", b"")
        _attach_mail(mail, attached, "forwarded.eml")


def _container(mail: EmailMessage, file: OutgoingAttachment) -> None:
    """A file of a type that holds other parts. A mail goes as a mail,
    since base64 is not allowed for one (RFC 2046 5.2.1). Any other goes
    as plain bytes: under its own type the reader of the mail would take
    it for a part of this one."""
    name = text.joined(file.filename)
    if file.content_type.lower() == "message/rfc822":
        _attach_mail(mail, file.data.replace(b"\x00", b""), name)
    else:
        _attach_bytes(mail, file.data, name)


# What the standard library raises on a mail it cannot write anew.
UNWRITABLE = (
    MessageError,
    ValueError,
    LookupError,
    AttributeError,
    TypeError,
    RecursionError,
)


def _attach_mail(mail: EmailMessage, source: bytes, filename: str) -> None:
    """``source`` attached as a mail, or as a file where it cannot be
    written in 7 bits, such as a body beyond ASCII that names no charset
    (decided 2026-12-22)."""
    try:
        original = message_from_bytes(source, policy=default)
        original.as_bytes(policy=mail.policy)
    except UNWRITABLE:
        _attach_bytes(mail, source, filename)
        return
    mail.add_attachment(original, filename=filename)


def _attach_bytes(mail: EmailMessage, data: bytes, filename: str) -> None:
    mail.add_attachment(
        data, maintype="application", subtype="octet-stream", filename=filename
    )


def body_text(message: DraftMessage) -> str:
    """The text part: ``text``, or for a message written as HTML only, the
    text made from its HTML, for clients that show text alone."""
    if message.text:
        return message.text
    return plaintext.from_html(message.html) if message.html else ""


# --- replies and forwards --------------------------------------------------------


def references(original_raw: bytes) -> ThreadHeaders:
    """The headers of a reply to the original: In-Reply-To, the
    original's Message-ID, and the References, the original's own, then
    its Message-ID (RFC 5322 3.6.4). Read as ``convert`` reads them. An id
    beyond ASCII is left out: no header of the reply can name it. The
    reply's own Message-ID is made when it is written."""
    original = ParsedMessage(original_raw)
    message_id = next(iter(_nameable(original.message_id)), None)
    chain = tuple(_nameable(*original.references))
    if not chain:
        chain = tuple(_nameable(original.in_reply_to))
    return ThreadHeaders(
        in_reply_to=message_id,
        references=(*chain, message_id) if message_id else chain,
    )


def _nameable(*ids: str | None) -> list[str]:
    return [each for each in ids if each and each.isascii()]


def prefixed(prefix: str, subject: str | None) -> str:
    """``Re: Subject`` or ``Fwd: Subject``, not ``Re: Re: Subject``. On one
    line, whatever the original's subject carried."""
    subject = text.joined(subject or "").strip()
    if subject.lower().startswith(prefix.lower()):
        return subject
    return f"{prefix} {subject}".strip()


def quoted(original: Message, text: str | None) -> str:
    """The reply's text above the original, quoted with ``> ``."""
    when = dated(original.date) if original.date else "an unknown date"
    who = _who(original.sender)
    lines = (original.text_body or "").splitlines() or [""]
    quote = "\n".join(f"> {line}" if line else ">" for line in lines)
    return _without_nul(f"{text or ''}\n\nOn {when}, {who} wrote:\n{quote}\n")


def forwarded(original: Message, text: str | None) -> str:
    """The forward's text above the original with its headers, the way
    common mail clients write it."""
    block = [
        "---------- Forwarded message ----------",
        f"From: {_who(original.sender)}",
        f"Date: {dated(original.date) if original.date else '-'}",
        f"Subject: {original.subject or ''}",
        f"To: {', '.join(_who(a) for a in original.to) or '-'}",
    ]
    if original.cc:
        block.append(f"Cc: {', '.join(_who(a) for a in original.cc)}")
    return _without_nul(
        f"{text or ''}\n\n" + "\n".join(block) + f"\n\n{original.text_body or ''}\n"
    )


def quoted_html(original: Message, html: str, heading: str) -> str:
    """The reply's or forward's HTML above the original in a blockquote."""
    body = original.html_body or f"<pre>{escape(original.text_body or '')}</pre>"
    return _without_nul(
        f"{html}<br><div>{escape(heading)}</div>"
        f'<blockquote style="margin:0 0 0 .8ex;border-left:1px solid #ccc;'
        f'padding-left:1ex">{body}</blockquote>'
    )


def _without_nul(value: str) -> str:
    """``value`` without its NUL characters. What an original holds goes
    into a reply or a forward without them: IMAP takes no NUL in a
    message, and the caller's own text cannot hold one."""
    return value.replace("\x00", "")


def _who(address: Address | None) -> str:
    """Who wrote the original, for people to read."""
    if address is None:
        return "unknown"
    return addresses.readable(text.joined(address.name or ""), address.email)


def _address(recipient: Recipient) -> str:
    return _formatted(recipient.name, recipient.email)


def _formatted(name: str | None, email: str) -> str:
    """``Name <address>`` for a header, the name on one line whatever message
    it came from, the domain in punycode."""
    local, _, domain = wire_address(email).rpartition("@")
    return str(
        HeaderAddress(
            display_name=text.joined(name or ""), username=local, domain=domain
        )
    )
