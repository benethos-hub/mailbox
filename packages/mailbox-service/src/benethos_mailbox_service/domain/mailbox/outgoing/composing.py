"""A message composed to send or keep as a draft: from the account's
address, with a fresh Date and Message-ID, a reply or forward made from
its original, the attachments it names of other messages fetched."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Generic, TypeVar

from benethos_mailbox_common.mail import plaintext
from benethos_mailbox_common.values import text

from ....common.shown_text import shown_text
from ....data.mail import compose
from ....data.models import (
    DraftMessage,
    Message,
    MessageReference,
    OutgoingAttachment,
    Recipient,
)
from ....errors import BadRequestError, missing_message
from ...rights import Access
from ..calls import Calls
from ..reach import reach_of
from ..reading import Reading
from . import checks, replies

M = TypeVar("M", bound=DraftMessage)


@dataclass(frozen=True, slots=True)
class Composed(Generic[M]):
    """A message as bytes, its Message-ID, the message as filled in, and
    the original a reference named, if any."""

    raw: bytes
    message_id: str
    message: M
    original: Message | None


async def _text_of(html: str) -> str:
    """The text part of a message written as HTML only, as
    ``compose.body_text`` makes it, off the event loop. HTML no text can
    be made of is refused: it is the caller's own."""
    try:
        return await shown_text(None, html)
    except plaintext.UnreadableError:
        raise BadRequestError(
            "no text can be made of html: send a text beside it, which is "
            "taken as it is",
            field="html",
        ) from None


class Composer:
    def __init__(
        self, calls: Calls, reading: Reading, clock: Callable[[], datetime]
    ) -> None:
        self._calls = calls
        self._reading = reading
        self._clock = clock

    async def make(
        self, access: Access, account_id: str, message: M, *, draft: bool
    ) -> Composed[M]:
        """The message as bytes, from the account's address, with a fresh
        Date and Message-ID. A reference is filled in from the original,
        which must be in a folder the caller may read. A forward passes on
        no more of it than the caller may read itself."""
        account = self._calls.record(account_id)
        extras = compose.NO_EXTRAS
        original: Message | None = None
        if message.html and not message.text:
            made = await _text_of(message.html)
            message = message.model_copy(update={"text": made or None})
        reference = message.reference
        if reference is not None:
            original = await self._reading.message(account_id, reference.message_id)
            await self._reached(access, "get_message", account_id, original)
            carried = checks.carried(reference, original)
            if carried is not None:
                access.require(carried, account_id)
                await self._reached(access, carried, account_id, original)
            message, extras = await self._answer(
                account_id, account.email, message, reference, original
            )
        message_id = compose.new_message_id(account.email)
        written = compose.message(
            message,
            # One stored before names were checked may break a line.
            Recipient.model_construct(
                email=account.email,
                name=text.joined(account.display_name or "") or None,
            ),
            self.date(),
            message_id,
            extras,
            draft=draft,
            reference=compose.write_reference(reference) if reference else None,
        )
        return Composed(checks.within_a_mail(written), message_id, message, original)

    async def _reached(
        self, access: Access, operation: str, account_id: str, message: Message
    ) -> None:
        """Refuse a message in a folder ``operation`` does not reach, as
        one that is not there."""
        reach = await reach_of(self._calls, access, operation, account_id)
        if reach is not None and not reach.sees(message.folder_ids):
            raise missing_message(message.id)

    def date(self) -> datetime:
        """Now, by the service's clock. ``compose`` writes it in UTC."""
        return self._clock()

    async def with_sources(self, access: Access, account_id: str, message: M) -> M:
        """``message`` with the attachments it names of other messages
        fetched, before its own. Each message must be in a folder the
        caller may read attachments in."""
        if not message.attachments_from:
            return message
        reach = await reach_of(self._calls, access, "get_attachment", account_id)
        fetched = []
        for source in message.attachments_from:
            if reach is not None:
                holder = await self._reading.message(account_id, source.message_id)
                if not reach.sees(holder.folder_ids):
                    raise missing_message(source.message_id)
            fetched.append(
                await self.attachment(
                    account_id, source.message_id, source.attachment_id
                )
            )
        attachments = [*fetched, *message.attachments]
        checks.sized(attachments)
        return message.model_copy(
            update={"attachments": attachments, "attachments_from": []}
        )

    async def attachment(
        self, account_id: str, message_id: str, attachment_id: str
    ) -> OutgoingAttachment:
        """An attachment of a stored message, to attach again. Not checked
        as a caller's would be: a stranger named it, and a name too long for
        the API, which the message carried, goes again as it came."""
        found = await self._reading.attachment(account_id, message_id, attachment_id)
        return OutgoingAttachment.model_construct(
            filename=found.filename or attachment_id,
            content_type=found.content_type,
            data=found.data,
        )

    async def _answer(
        self,
        account_id: str,
        own_address: str,
        message: M,
        reference: MessageReference,
        original: Message,
    ) -> tuple[M, compose.Extras]:
        """Fetch what the reply or forward needs of the original. ``replies``
        makes it."""
        raw = await self._calls.on_message(
            account_id, reference.message_id, lambda p, native: p.get_raw(native)
        )
        if reference.action != "forward":
            return replies.reply(
                message, reference.action, original, raw, own_address, reference.quote
            )
        files: list[OutgoingAttachment] = []
        if reference.forward_as == "inline" and reference.quote:
            for attachment in original.attachments:
                content = await self._reading.attachment(
                    account_id, reference.message_id, attachment.id
                )
                # Not checked, as in ``attachment``: a stranger named it.
                files.append(
                    OutgoingAttachment.model_construct(
                        filename=attachment.filename or attachment.id,
                        content_type=attachment.content_type,
                        data=content.data,
                    )
                )
        return replies.forward(
            message, reference.forward_as, original, raw, files, reference.quote
        )
