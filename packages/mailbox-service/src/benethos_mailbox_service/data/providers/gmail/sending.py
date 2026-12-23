"""Sending and drafts as Gmail's raw messages.

``messages.send`` sends and keeps the copy in Sent itself. A draft has an
id of its own at Gmail, but the API names it by the id of the message
that holds it: that message has the label ``DRAFT``. Gmail gives a
draft a new message when it is replaced, so a replaced draft gets a
new id.

Gmail puts a reply into the thread of the mail it answers only when it
is told the thread, besides ``In-Reply-To``, ``References`` and a
matching subject. A reply and its draft name it, found by the answered
mail's ``Message-ID``.

A ``Message-ID`` goes into a Gmail search only when it is written in the
characters of ``_SEARCHABLE``, none of which ends the term or starts
another one. Another one is not looked for: the outbox then cannot tell
whether the mail went out, and a reply starts a thread of its own.
"""

from __future__ import annotations

import re

from ....common.opaque import to_base64
from ....errors import MailboxServiceError, NotSupportedError, missing
from ...mail import outbound, parse
from ...models import MessageSummary, Page, SentMessage
from ...protocols import path_part
from .. import rules
from . import mappers, reading
from .api import GmailApi
from .messages import list_messages
from .shapes import Draft, Drafts, GmailMessage, Messages


async def send(
    api: GmailApi, raw: bytes, sender: str, recipients: list[str]
) -> SentMessage:
    """Gmail takes the recipients from the headers. Those the headers do
    not name are the Bcc ones: they go in a Bcc header, which Gmail takes
    out before delivery and keeps in the copy."""
    with rules.before_the_send():
        body = await _in_thread(
            api, raw, {"raw": to_base64(outbound.with_bcc(raw, recipients))}
        )
    sent = await api.read(
        GmailMessage, "POST", "/messages/send", json_body=body, sends=True
    )
    return await rules.sent(lambda: reading.summary(api, sent.id))


async def list_drafts(
    api: GmailApi, limit: int, cursor: str | None
) -> Page[MessageSummary]:
    return await list_messages(api, mappers.DRAFT, limit, cursor, None)


async def save_draft(api: GmailApi, raw: bytes, replaces: str | None) -> MessageSummary:
    body = {"message": await _in_thread(api, raw, {"raw": to_base64(raw)})}
    if replaces is None:
        draft = await api.read(Draft, "POST", "/drafts", json_body=body)
    else:
        draft_id = await _draft_id(api, replaces)
        draft = await api.read(
            Draft, "PUT", f"/drafts/{path_part(draft_id)}", json_body=body
        )
    stored = await reading.summary(api, draft.message.id) if draft.message else None
    if stored is None:
        raise rules.lost("draft")
    return stored


async def get_draft(api: GmailApi, draft_id: str) -> bytes:
    found = await _draft_message(api, draft_id)
    return reading.source(found)


async def delete_draft(api: GmailApi, draft_id: str) -> None:
    gmail_id = await _draft_id(api, draft_id)
    with reading.by_id(draft_id, _missing_draft):
        await api.call("DELETE", f"/drafts/{path_part(gmail_id)}")


# The characters RFC 5322 allows in an atom, the dot and the at sign
# between atoms, but not the braces, which Gmail reads as a group of terms.
_SEARCHABLE = re.compile(r"[A-Za-z0-9!#$%&'*+/=?^_`|~.@-]+")


def _searchable(message_id_header: str) -> str | None:
    """The Message-ID without its brackets, ``None`` when a search could
    not take it as it is."""
    bare = message_id_header.strip("<>")
    return bare if _SEARCHABLE.fullmatch(bare) else None


async def find_sent(api: GmailApi, message_id_header: str) -> bool:
    """Whether the sent mail holds a message with this Message-ID. A draft
    with it is not sent mail. A Message-ID a search cannot take is not
    looked for: neither yes nor no would be true."""
    bare = _searchable(message_id_header)
    if bare is None:
        raise NotSupportedError("this Message-ID cannot be looked for in Gmail")
    params = [
        ("q", f"rfc822msgid:{bare} in:sent"),
        ("maxResults", "1"),
    ]
    found = await api.read(Messages, "GET", "/messages", params=params)
    return bool(found.messages)


_EMPTY_LINE = re.compile(rb"\r?\n\r?\n")


async def _in_thread(
    api: GmailApi, raw: bytes, message: dict[str, str]
) -> dict[str, str]:
    """``message`` with the thread of the mail ``raw`` answers, where
    Gmail has that mail."""
    # The header alone: a mail with files takes long to take apart, in
    # which nobody else is answered.
    head = _EMPTY_LINE.split(raw, maxsplit=1)[0]
    answered = _searchable(parse.thread_headers_of(head).in_reply_to or "")
    if answered is None:
        return message
    params = [
        ("q", f"rfc822msgid:{answered}"),
        ("maxResults", "1"),
        ("includeSpamTrash", "true"),
    ]
    found = await api.read(Messages, "GET", "/messages", params=params)
    thread = next((m.thread_id for m in found.messages if m.thread_id), None)
    return {**message, "threadId": thread} if thread else message


async def _draft_message(api: GmailApi, draft_id: str) -> GmailMessage:
    """The message of a draft with its source. Only drafts: any other id
    is not found, so the draft operations reach no other mail."""
    with reading.by_id(draft_id, _missing_draft):
        found = await reading.with_source(api, draft_id)
    if mappers.DRAFT not in found.label_ids:
        raise missing("draft", draft_id)
    return found


async def _draft_id(api: GmailApi, draft_id: str) -> str:
    """Gmail's id of the draft whose message is ``draft_id``."""
    if reading.is_id(draft_id):
        asked = [("maxResults", str(reading.PAGE_SIZE))]
        async for page in api.pages(Drafts, "/drafts", asked):
            for draft in page.drafts:
                if draft.message is not None and draft.message.id == draft_id:
                    return draft.id
    raise missing("draft", draft_id)


def _missing_draft(draft_id: str) -> MailboxServiceError:
    return missing("draft", draft_id)
