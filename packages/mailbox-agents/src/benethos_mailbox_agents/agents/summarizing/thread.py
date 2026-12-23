"""The unit thread: the mail to summarize with the earlier mails of its
thread, as many as fit beside it.

The service answers a thread without the text of its mails, so each
earlier mail is read on its own, from the newest back, and only while
room is left. See docs/mailbox-agents/concept/agent-summarizing.md.
"""

from __future__ import annotations

from datetime import UTC, datetime

from ...contract import Reader
from ...errors import MessageGoneError
from ...records import MailMessage
from .schema import MAX_TEXT

__all__ = ["MAX_MESSAGES", "earlier"]

# The most mails the model is given at once, the one to summarize among
# them.
MAX_MESSAGES = 10

# After any date a message can carry.
_LAST = datetime.max.replace(tzinfo=UTC)


def _came(message: MailMessage) -> tuple[datetime, datetime]:
    """When a mail came, for its place in the thread: as the service orders
    a thread, by its received time, else its Date header, and among those
    of the same time by its Date header. Mail put in at once, as a copy or
    an import, shares its received time."""
    return _aware(message.received or message.date), _aware(message.date)


def _aware(found: datetime | None) -> datetime:
    """``found`` in UTC where it names no zone, after any date when none."""
    if found is None:
        return _LAST
    return found if found.tzinfo else found.replace(tzinfo=UTC)


async def earlier(message: MailMessage, reader: Reader) -> list[MailMessage]:
    """The mails of the thread of ``message`` before it, oldest first,
    each with its text cut to what is left of :data:`MAX_TEXT` after the
    text of ``message`` and of the later ones. None for a mail without a
    thread. A mail gone since, or one without text, is left out."""
    if message.thread_id is None:
        return []
    thread = await reader.thread(message.ref.account_id, message.thread_id)
    # The order of the service, with the Date header deciding among mails
    # of the same received time, which the service leaves as they came.
    entries = sorted(thread.messages, key=_came)
    # A list without the mail itself, one too new for it or older than the
    # newest mails a long thread is listed with, has only those before it.
    place = next(
        (n for n, entry in enumerate(entries) if entry.ref == message.ref),
        sum(_came(entry) < _came(message) for entry in entries),
    )
    room = MAX_TEXT - len(message.text[:MAX_TEXT])
    taken: list[MailMessage] = []
    for entry in reversed(entries[:place]):
        if room <= 0 or len(taken) >= MAX_MESSAGES - 1:
            break
        try:
            found = await reader.message(entry.ref)
        except MessageGoneError:
            continue
        text = found.text[:room]
        if not text.strip():
            continue
        taken.append(found.model_copy(update={"text": text}))
        room -= len(text)
    return taken[::-1]
