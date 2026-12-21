"""Replies and forwards (CONCEPT 6.4), made from the original: recipients
where the caller named none, subject, quote and what goes with it.

Pure functions: the service fetches the original, these decide what
the answer looks like.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, TypeVar

from ....data.mail import compose
from ....data.models import (
    DraftMessage,
    Mark,
    Message,
    MessageReference,
    OutgoingAttachment,
    Recipient,
)
from ....errors import BadRequestError

# A message to send or a draft: what goes in comes out, filled in.
M = TypeVar("M", bound=DraftMessage)


def reply(
    message: M,
    action: str,
    original: Message,
    raw: bytes,
    own_address: str,
    quote: bool = True,
) -> tuple[M, compose.Extras]:
    """``reply`` or ``reply_all``, in the original's thread. Without
    ``quote`` the text is left as it is."""
    thread = compose.references(raw)
    changes: dict[str, Any] = {
        "subject": message.subject or compose.prefixed("Re:", original.subject),
    }
    if quote:
        changes["text"] = compose.quoted(original, compose.body_text(message) or None)
    if quote and message.html is not None:
        changes["html"] = compose.quoted_html(
            original, message.html, "Original message"
        )
    if not message.recipients():
        changes.update(_recipients(original, action, own_address))
    return (
        message.model_copy(update=changes),
        compose.Extras(in_reply_to=thread.in_reply_to, references=thread.references),
    )


def forward(
    message: M,
    forward_as: str,
    original: Message,
    raw: bytes,
    files: list[OutgoingAttachment],
    quote: bool = True,
) -> tuple[M, compose.Extras]:
    """``inline``: quoted with its headers, ``files`` attached.
    ``attachment``: the unchanged original as ``message/rfc822``. Without
    ``quote`` nothing of the original is added."""
    changes: dict[str, Any] = {
        "subject": message.subject or compose.prefixed("Fwd:", original.subject)
    }
    if not quote:
        return message.model_copy(update=changes), compose.NO_EXTRAS
    if forward_as == "attachment":
        return message.model_copy(update=changes), compose.Extras(attached_message=raw)
    changes["text"] = compose.forwarded(original, compose.body_text(message) or None)
    if message.html is not None:
        changes["html"] = compose.quoted_html(
            original, message.html, "Forwarded message"
        )
    return message.model_copy(update=changes), compose.Extras(attachments=tuple(files))


@dataclass(frozen=True, slots=True)
class Answer:
    """What a reply or a forward takes from its original where the caller
    names nothing: its recipients and its subject."""

    to: list[Recipient]
    cc: list[Recipient]
    subject: str


def answer_of(original: Message, action: str, own_address: str) -> Answer:
    """The recipients and the subject ``reply``, ``reply_all`` or
    ``forward`` of ``original`` takes, as ``reply`` and ``forward`` fill
    them. A forward names nobody, nor does a reply to an original that
    names nobody to reply to."""
    if action == "forward":
        return Answer([], [], compose.prefixed("Fwd:", original.subject))
    try:
        found = _recipients(original, action, own_address)
    except BadRequestError:
        found = {"to": [], "cc": []}
    return Answer(found["to"], found["cc"], compose.prefixed("Re:", original.subject))


def answered_keyword(reference: MessageReference) -> str:
    """The keyword the original gets, so other clients show it too."""
    if reference.action == "forward":
        return Mark.FORWARDED.value
    return Mark.ANSWERED.value


def _recipients(
    original: Message, action: str, own_address: str
) -> dict[str, list[Recipient]]:
    """To the original's Reply-To, else its sender. For reply_all also to
    everyone it went to, except this account."""
    first = original.reply_to or ([original.sender] if original.sender else [])
    to = [Recipient(email=a.email, name=a.name) for a in first]
    cc: list[Recipient] = []
    if action == "reply_all":
        seen = {own_address.lower(), *(r.email.lower() for r in to)}
        for address in (*original.to, *original.cc):
            if address.email.lower() not in seen:
                seen.add(address.email.lower())
                cc.append(Recipient(email=address.email, name=address.name))
    if not to and not cc:
        raise BadRequestError("the original names nobody to reply to")
    return {"to": to, "cc": cc}
