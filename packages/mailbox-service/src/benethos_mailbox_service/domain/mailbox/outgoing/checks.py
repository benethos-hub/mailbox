"""What a message to send or to keep as a draft must be: the caller's
rights, the size of its attachments, its recipients. And whether a draft
sent back is the one stored."""

from __future__ import annotations

from benethos_mailbox_common.values import sizes

from ....common import mail_sizes
from ....data.mail import convert
from ....data.models import (
    Address,
    DraftMessage,
    Message,
    MessageReference,
    OutgoingAttachment,
    Recipient,
)
from ....errors import BadRequestError
from ...rights import Access

# What one message may carry.
MAX_RECIPIENTS = 100
MAX_ATTACHMENT_BYTES = mail_sizes.ATTACHMENT_BYTES
# The whole mail as written, the files of a forwarded original among it.
MAX_MESSAGE_BYTES = mail_sizes.MESSAGE_BYTES


def require(
    access: Access, operation: str, account_id: str, message: DraftMessage
) -> None:
    """The operation's right and, with a reference, the right to read: a
    reply quotes the original and a forward passes it on. Attachments of
    other messages need the right to read those. Whoever may only send or
    write drafts must not get at mail this way. What a forward carries
    beyond the text is asked for once the original is read (``carried``).
    Then the size."""
    access.require(operation, account_id)
    if message.reference is not None:
        access.require("get_message", account_id)
    if message.attachments_from:
        access.require("get_attachment", account_id)
    sized(message.attachments)


def carried(reference: MessageReference, original: Message) -> str | None:
    """The operation that hands out what a forward carries of its original
    beyond the text: its files, or its whole source. None for a reply, for
    an original without files and without the quote."""
    if reference.action != "forward" or not reference.quote:
        return None
    if reference.forward_as == "attachment":
        return "get_message_raw"
    return "get_attachment" if original.attachments else None


def sized(attachments: list[OutgoingAttachment], kept: int = 0) -> None:
    """No more bytes in attachments than one message carries. ``kept``: the
    bytes of those a stored draft keeps, which count with the new ones."""
    if kept + sum(len(a.data) for a in attachments) > MAX_ATTACHMENT_BYTES:
        which = "the attachments, those kept included," if kept else "the attachments"
        raise BadRequestError(f"{which} exceed {sizes.megabytes(MAX_ATTACHMENT_BYTES)}")


def within_a_mail(raw: bytes) -> bytes:
    """No larger mail than the service reads itself: a draft beyond it
    could be neither opened nor sent again."""
    if len(raw) > MAX_MESSAGE_BYTES:
        raise BadRequestError(
            f"the mail as a whole exceeds {sizes.megabytes(MAX_MESSAGE_BYTES)}"
        )
    return raw


def limited(recipients: list[str]) -> list[str]:
    """No more recipients than the service carries. Checked once composed:
    a reply takes its recipients from the original."""
    if len(recipients) > MAX_RECIPIENTS:
        raise BadRequestError(f"at most {MAX_RECIPIENTS} recipients")
    return recipients


def addressed(recipients: list[str]) -> list[str]:
    """A message to send needs at least one recipient. A reply finds them
    in the original, a forward or a plain message brings its own."""
    if not recipients:
        raise BadRequestError("a message needs at least one recipient", "to")
    return limited(recipients)


def unchanged(
    stored: convert.StoredDraft, draft: DraftMessage, keep: list[str] | None
) -> bool:
    """Whether ``draft`` is the draft as it is stored: the same addresses,
    subject, bodies and original, every attachment kept and none added.
    Whitespace counts as one space, as a form sends a text back."""
    if draft.attachments or draft.attachments_from:
        return False
    if sorted(keep or []) != sorted(stored.attachment_sizes):
        return False
    if draft.reference is not None and draft.reference.quote:
        return False  # composing adds the quote again

    def people(values: list[Recipient] | list[Address]) -> list[tuple[str, str]]:
        return [(v.email.lower(), (v.name or "").strip()) for v in values]

    def words(value: str | None) -> str:
        return " ".join((value or "").split())

    def original(reference: MessageReference | None) -> tuple[str, ...] | None:
        if reference is None:
            return None
        return (reference.message_id, reference.action, reference.forward_as)

    return (
        people(draft.to) == people(stored.to)
        and people(draft.cc) == people(stored.cc)
        and people(draft.bcc) == people(stored.bcc)
        and people(draft.reply_to) == people(stored.reply_to)
        and words(draft.subject) == words(stored.subject)
        # Written as HTML alone, a draft has the text the service made of it.
        and (
            (draft.text is None and draft.html is not None)
            or words(draft.text) == words(stored.text)
        )
        and words(draft.html) == words(stored.html)
        and original(draft.reference) == original(stored.reference)
    )
