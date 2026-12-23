"""A parsed message to the neutral model: what the message itself says.

Headers, addresses, date, bodies and attachments, whatever protocol brought
the bytes. What only a protocol knows (ids, folders, flags) the adapter adds.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from ...common.numbers import whole
from ...errors import missing
from ..models import Address, Attachment, AttachmentContent, MessageReference
from . import authentication
from .compose import REFERENCE_HEADER, read_reference
from .parse import ParsedMessage


def summary_fields(
    msg: ParsedMessage, trust: authentication.Trust | None = None
) -> dict[str, Any]:
    """Subject, sender, recipients and date, from the headers alone, and
    what the receiving server ``trust`` names stated about the sender."""
    entries = msg.all_headers(authentication.HEADER)
    return {
        "subject": msg.subject,
        "from": msg.sender,
        "to": msg.to,
        "date": msg.date,
        # From the header alone: parts that are attached come in a
        # multipart/mixed, those the body shows in a multipart/related.
        "has_attachments": msg.content_type.startswith("multipart/mixed"),
        "sender_check": authentication.sender_check(entries, msg.sole_sender, trust),
    }


def server_names(msg: ParsedMessage) -> list[str | None]:
    """The authserv-id of each Authentication-Results entry of a message,
    for a person to choose the account's own server from: one place per
    entry, in the order of the mail, None where the name is no host
    name."""
    return authentication.authserv_ids(msg.all_headers(authentication.HEADER))


def thread_fields(msg: ParsedMessage) -> dict[str, Any]:
    """The headers that tie a message to others: its own id, what it
    answers, and the reference a draft of this service keeps."""
    return {
        "message_id_header": msg.message_id,
        "in_reply_to": msg.in_reply_to,
        "reference": read_reference(msg.header(REFERENCE_HEADER)),
    }


def message_fields(msg: ParsedMessage) -> dict[str, Any]:
    """What a whole message adds to its summary: further addresses, the
    thread headers, the bodies and the attachments."""
    attachments = [
        Attachment(
            id=attachment_id(index),
            filename=part.filename,
            content_type=part.content_type,
            size=part.size,
            inline=part.inline,
        )
        for index, part in enumerate(msg.attachments)
    ]
    return {
        "cc": msg.cc,
        "bcc": msg.bcc,
        "reply_to": msg.reply_to,
        **thread_fields(msg),
        "text_body": msg.text,
        "html_body": msg.html,
        "attachments": attachments,
        "has_attachments": any(part.attached for part in msg.attachments),
    }


@dataclass(frozen=True, slots=True)
class StoredDraft:
    """What a stored draft holds, in the terms a new version of it uses."""

    to: list[Address]
    cc: list[Address]
    bcc: list[Address]
    reply_to: list[Address]
    subject: str | None
    text: str | None
    html: str | None
    reference: MessageReference | None
    # The size of each attachment, by its id.
    attachment_sizes: dict[str, int]


def stored_draft(raw: bytes) -> StoredDraft:
    msg = ParsedMessage(raw)
    return StoredDraft(
        to=msg.to,
        cc=msg.cc,
        bcc=msg.bcc,
        reply_to=msg.reply_to,
        subject=msg.subject,
        text=msg.text,
        html=msg.html,
        reference=read_reference(msg.header(REFERENCE_HEADER)),
        attachment_sizes={
            attachment_id(i): part.size for i, part in enumerate(msg.attachments)
        },
    )


def attachment_id(index: int) -> str:
    """The id of an attachment: its place in the message."""
    return f"att_{index}"


def attachment(msg: ParsedMessage, attachment_id: str) -> AttachmentContent:
    """One attachment with its bytes, by the id ``message_fields`` gave it."""
    prefix, _, number = attachment_id.partition("_")
    index = whole(number) if prefix == "att" else None
    if index is None or index >= len(msg.attachments):
        raise missing("attachment", attachment_id)
    part = msg.attachments[index]
    return AttachmentContent(
        filename=part.filename,
        content_type=part.content_type,
        data=part.payload,
        charset=part.charset,
    )


def attachment_of(raw: bytes, attachment_id: str) -> AttachmentContent:
    """``attachment`` of a message's source, for an adapter that reads the
    whole message to give one of its files."""
    return attachment(ParsedMessage(raw), attachment_id)
