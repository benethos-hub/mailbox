"""The answers of the mailbox client as records of :mod:`records`, each
text made sound, what is one line by its nature made one, and each
record built only of what the API describes.
The folders of a message come in from the caller, which asks the
service for them."""

from __future__ import annotations

from collections.abc import Iterable

from benethos_mailbox_client import models as wire
from benethos_mailbox_common.mail import plaintext
from benethos_mailbox_common.values import text as text_values

from ...errors import MessageUnreadableError
from ...records import (
    Address,
    Attachment,
    FolderRef,
    Headline,
    MailMessage,
    MessageRef,
    Thread,
)
from ..answers import as_described, sound, sound_or_none

__all__ = ["as_headline", "as_message", "as_thread", "as_thread_entry"]


def _one_line(value: str | None) -> str | None:
    """What a sender wrote where one line is meant, such as a subject. An
    encoded word may hold line breaks, and a prompt puts the value on a
    line of its own: each run of breaks becomes a space."""
    return None if value is None else text_values.joined(sound(value))


def _record(found: wire.Address) -> Address:
    email = text_values.joined(sound(found.email))
    return Address(email=email, name=_one_line(found.name))


def _address(found: wire.Address | None) -> Address | None:
    return _record(found) if found else None


def _addresses(found: Iterable[wire.Address]) -> tuple[Address, ...]:
    return tuple(_record(a) for a in found)


def _text(found: wire.Message) -> str:
    """The text part, else the visible text of the HTML part, as the mail
    page and the MCP server read it. A mail none can be made of is
    refused, so the loop goes on with the next."""
    text, html = sound_or_none(found.text_body), sound_or_none(found.html_body)
    try:
        return plaintext.mail_text(text, html)
    except plaintext.UnreadableError as exc:
        raise MessageUnreadableError(str(exc)) from None


def as_headline(ref: MessageRef, found: wire.MessageSummary) -> Headline:
    with as_described():
        subject = _one_line(found.subject)
        return Headline(ref=ref, subject=subject, sender=_address(found.sender))


def as_message(
    ref: MessageRef, found: wire.Message, folders: tuple[FolderRef, ...]
) -> MailMessage:
    """A whole message, with its text and its attachments."""
    with as_described():
        return MailMessage(
            ref=ref,
            thread_id=found.thread_id,
            folders=folders,
            subject=_one_line(found.subject),
            sender=_address(found.sender),
            to=_addresses(found.to),
            cc=_addresses(found.cc),
            date=found.date,
            received=found.received,
            keywords=tuple(map(sound, found.keywords)),
            text=_text(found),
            attachments=tuple(
                Attachment(
                    filename=_one_line(a.filename),
                    content_type=a.content_type,
                    size=a.size,
                    inline=a.inline,
                    id=a.id,
                )
                for a in found.attachments
            ),
            message_id_header=found.message_id_header,
            in_reply_to=found.in_reply_to,
            sender_check=found.sender_check.result,
        )


def as_thread_entry(
    account_id: str, item: wire.MessageSummary, folders: tuple[FolderRef, ...]
) -> MailMessage:
    """A message of a thread, without its text."""
    with as_described():
        return MailMessage(
            ref=MessageRef(account_id=account_id, message_id=item.id),
            thread_id=item.thread_id,
            folders=folders,
            subject=_one_line(item.subject),
            sender=_address(item.sender),
            to=_addresses(item.to),
            date=item.date,
            received=item.received,
            keywords=tuple(map(sound, item.keywords)),
        )


def as_thread(found: wire.Thread, messages: list[MailMessage]) -> Thread:
    with as_described():
        return Thread(id=found.id, messages=tuple(messages))
