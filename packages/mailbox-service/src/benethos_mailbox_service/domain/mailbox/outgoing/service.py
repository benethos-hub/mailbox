"""Sending and drafts: a message composed from the account's address, a
reply or forward made from its original, drafts kept until they are sent.
Composing is in ``composing``, handing a message to the provider and
what follows in ``delivering``.

``MailboxService`` holds it as ``outgoing``, where both front ends reach
it.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from datetime import datetime

import anyio
from pydantic import BaseModel

from ....common.clock import utc_now
from ....common.settable import Settable
from ....data.mail import compose, convert, outbound
from ....data.models import (
    DraftMessage,
    MessageSummary,
    OutboxJob,
    OutgoingMessage,
    Page,
    SendFilter,
    SendRecord,
    SendResult,
)
from ....data.storage import OutboxRepository
from ....errors import ConflictError, NotFoundError
from ...accounts import NEEDS, drafts
from ...activity import ActivityLog
from ...rights import Access
from ..calls import Calls
from ..cursors import Cursors
from ..reach import permitted
from ..reading import Reading
from . import checks
from .composing import Composer
from .delivering import Delivery
from .idempotency import Idempotency
from .outbox import RETRY_HOURS, DraftsInHand, Outbox, OutboxJobs, QueuedSend
from .sending import Keep, SendControl


class Outgoing:
    def __init__(
        self,
        calls: Calls,
        reading: Reading,
        idempotency: Idempotency,
        sends: SendControl,
        cursors: Cursors,
        jobs: OutboxRepository,
        clock: Callable[[], datetime] = utc_now,
        activity: ActivityLog | None = None,
        retry_hours: Settable[int] = RETRY_HOURS,
    ) -> None:
        """``jobs`` hold the outbox, ``retry_hours`` how long its attempts
        go on."""
        self._calls = calls
        self._reading = reading
        self._cursors = cursors
        self._idempotency = idempotency
        self._sends = sends
        self._composer = Composer(calls, reading, clock)
        self._delivery = Delivery(calls, reading, sends, activity or ActivityLog(clock))
        self._in_hand = DraftsInHand()
        self.outbox = Outbox(
            calls, self._composer, sends, jobs, clock, retry_hours, self._in_hand
        )
        self.queued = QueuedSend(calls, self._delivery, self._in_hand)
        self.jobs = OutboxJobs(calls, sends, jobs, clock)

    # --- sending --------------------------------------------------------------------

    async def send_message(
        self,
        access: Access,
        account_id: str,
        message: OutgoingMessage,
        idempotency_key: str | None = None,
    ) -> SendResult:
        """Send from the account's address, with a fresh Date and
        Message-ID. Its own right: sending cannot be taken back. With an
        ``idempotency_key`` a retry returns the first result, and one whose
        first send may have gone out sends nothing."""
        checks.require(access, "send_message", account_id, message)
        await self._calls.require(account_id, NEEDS["send_message"])
        return await self._idempotency.send(
            account_id,
            idempotency_key,
            "send_message",
            message,
            lambda keep: self._send(access, account_id, message, keep),
            user_id=access.user_id,
        )

    async def _send(
        self,
        access: Access,
        account_id: str,
        message: OutgoingMessage,
        keep: Keep | None,
    ) -> SendResult:
        message = await self._composer.with_sources(access, account_id, message)
        composed = await self._composer.make(access, account_id, message, draft=False)
        message, original = composed.message, composed.original
        # Checked once composed: a reply finds its recipients in the original.
        recipients = checks.addressed(message.recipients())
        account = self._calls.record(account_id)
        result = await self._delivery.deliver(
            access,
            "send_message",
            account,
            composed.raw,
            recipients,
            composed.message_id,
            keep,
        )
        if message.reference is not None and original is not None:
            marked = False
            with self._delivery.after_sending(
                access, account, "the original is not marked"
            ):
                marked = await self._delivery.mark_answered(
                    account_id, message.reference, original
                )
            result = result.model_copy(update={"original_marked": marked})
        return result

    async def queue_message(
        self,
        access: Access,
        account_id: str,
        message: OutgoingMessage,
        send_at: datetime | None = None,
        idempotency_key: str | None = None,
    ) -> OutboxJob:
        """Put a message into the outbox: kept as a draft now, sent at
        ``send_at`` or at once. With an ``idempotency_key`` a retry returns
        the same job."""
        job = await self._idempotency.run(
            account_id,
            idempotency_key,
            "queue_message",
            _MessageToQueue(message=message, send_at=send_at),
            lambda: self.outbox.queue_message(access, account_id, message, send_at),
            OutboxJob,
            user_id=access.user_id,
        )
        return self._as_it_stands(job)

    async def queue_draft(
        self,
        access: Access,
        account_id: str,
        draft_id: str,
        send_at: datetime | None = None,
        idempotency_key: str | None = None,
    ) -> OutboxJob:
        """Put a draft into the outbox, sent at ``send_at`` or at once."""
        await permitted(self._calls, access, "send_draft", account_id)
        job = await self._idempotency.run(
            account_id,
            idempotency_key,
            "queue_draft",
            _DraftToQueue(draft_id=draft_id, send_at=send_at),
            lambda: self.outbox.queue_draft(access, account_id, draft_id, send_at),
            OutboxJob,
            user_id=access.user_id,
        )
        return self._as_it_stands(job)

    def _as_it_stands(self, job: OutboxJob) -> OutboxJob:
        """The job as it stands now: a repeated request answers what
        became of the first one, not how it stood then. One already
        removed is answered as it was stored."""
        try:
            return self.outbox.jobs.get(job.id)
        except NotFoundError:
            return job

    def list_sends(
        self,
        access: Access,
        account_id: str,
        *,
        limit: int,
        cursor: str | None,
        matching: SendFilter | None = None,
    ) -> Page[SendRecord]:
        """The audit of sends from an account, newest first."""
        return self._sends.list_sends(
            access, account_id, limit=limit, cursor=cursor, matching=matching
        )

    def list_all_sends(
        self,
        access: Access,
        *,
        account_ids: list[str] | None = None,
        limit: int,
        cursor: str | None = None,
        matching: SendFilter | None = None,
    ) -> Page[SendRecord]:
        """The sends of every account the caller may audit, or of those of
        ``account_ids`` among them, newest first."""
        return self._sends.list_all_sends(
            access,
            account_ids=account_ids,
            limit=limit,
            cursor=cursor,
            matching=matching,
        )

    # --- drafts ---------------------------------------------------------------------

    async def list_drafts(
        self, access: Access, account_id: str, *, limit: int, cursor: str | None
    ) -> Page[MessageSummary]:
        await permitted(self._calls, access, "list_drafts", account_id)
        opened = self._cursors.open(cursor)
        page = await self._calls.call(
            account_id, lambda p: drafts(p).list_drafts(limit=limit, cursor=opened)
        )
        return self._cursors.sealed(await self._calls.published_page(account_id, page))

    async def create_draft(
        self, access: Access, account_id: str, draft: DraftMessage
    ) -> MessageSummary:
        """Store a draft in the drafts folder, composed like a message to
        send. A reference is filled in now and remembered for the send."""
        checks.require(access, "create_draft", account_id, draft)
        await self._calls.require(account_id, NEEDS["create_draft"])
        draft = await self._composer.with_sources(access, account_id, draft)
        composed = await self._composer.make(access, account_id, draft, draft=True)
        checks.limited(composed.message.recipients())
        saved = await self._calls.call(
            account_id, lambda p: drafts(p).save_draft(composed.raw, None)
        )
        return await self._calls.published_one(account_id, saved)

    async def update_draft(
        self,
        access: Access,
        account_id: str,
        draft_id: str,
        draft: DraftMessage,
        *,
        keep_attachments: list[str] | None = None,
    ) -> MessageSummary:
        """Replace a draft. The provider stores a new message and removes
        the old one. The draft as stored, with the id it has from now on:
        the same where the domain maps ids (IMAP), else the provider's new
        one (Microsoft, JMAP). ``keep_attachments``: ids of attachments of
        the stored draft that go into the new one, before those the draft
        brings. Refused while a send has the draft: it would delete the new
        version as the one it sent."""
        checks.require(access, "update_draft", account_id, draft)
        await self._calls.require(account_id, NEEDS["update_draft"])
        async with self._held(account_id, draft_id):
            return await self._replaced(
                access, account_id, draft_id, draft, keep_attachments
            )

    async def _replaced(
        self,
        access: Access,
        account_id: str,
        draft_id: str,
        draft: DraftMessage,
        keep_attachments: list[str] | None,
    ) -> MessageSummary:
        # The draft, before anything of it is read: whoever may write
        # drafts may not read other mail this way.
        raw = await self._calls.on_message(
            account_id, draft_id, lambda p, native: drafts(p).get_draft(native)
        )
        before = convert.stored_draft(raw)
        if checks.unchanged(before, draft, keep_attachments):
            # Stored as it is: the provider is left alone.
            stored = await self._reading.message(account_id, draft_id)
            return await self._calls.published_one(account_id, stored)
        draft = await self._composer.with_sources(access, account_id, draft)
        if keep_attachments:
            sizes = before.attachment_sizes
            checks.sized(
                draft.attachments, sum(sizes.get(each, 0) for each in keep_attachments)
            )
            kept = [
                await self._composer.attachment(account_id, draft_id, attachment_id)
                for attachment_id in keep_attachments
            ]
            draft = draft.model_copy(update={"attachments": kept + draft.attachments})
        composed = await self._composer.make(access, account_id, draft, draft=True)
        checks.limited(composed.message.recipients())
        saved = await self._calls.replace_draft(account_id, draft_id, composed.raw)
        return await self._calls.published_one(account_id, saved)

    async def send_draft(
        self,
        access: Access,
        account_id: str,
        draft_id: str,
        idempotency_key: str | None = None,
    ) -> SendResult:
        """Send a draft as it is stored, dated now, then delete it. Its own
        right, like ``send_message``. The draft was written by whoever may
        write drafts. With an ``idempotency_key`` a retry returns the first
        result, and one whose first send may have gone out sends nothing."""
        await permitted(self._calls, access, "send_draft", account_id)
        return await self._idempotency.send(
            account_id,
            idempotency_key,
            "send_draft",
            _DraftToSend(draft_id=draft_id),
            lambda keep: self._send_draft_once(access, account_id, draft_id, keep),
            user_id=access.user_id,
        )

    async def _send_draft_once(
        self, access: Access, account_id: str, draft_id: str, keep: Keep | None
    ) -> SendResult:
        async with self._held(account_id, draft_id):
            job = self.outbox.waiting(account_id, draft_id)
            return await self._send_draft(access, account_id, draft_id, keep, job)

    def _held(self, account_id: str, draft_id: str) -> anyio.Lock:
        """The draft for one request alone. One that has it now is not
        waited for: a send whose outcome is not known must not be followed
        by another."""
        hold = self._in_hand.get((account_id, draft_id))
        if hold.locked():
            raise ConflictError("this draft is being sent or changed now")
        return hold

    async def _send_draft(
        self,
        access: Access,
        account_id: str,
        draft_id: str,
        keep: Keep | None,
        job: OutboxJob | None,
    ) -> SendResult:
        """``job``: the one the draft waits with, ended by this send. The
        mail goes out under its Message-ID, by which the job finds it."""
        account = self._calls.record(account_id)
        stored = await self._calls.on_message(
            account_id, draft_id, lambda p, native: drafts(p).get_draft(native)
        )
        message_id = job.message_id_header if job is not None else None
        out = outbound.outgoing(
            stored,
            self._composer.date(),
            message_id or compose.new_message_id(account.email),
        )
        recipients = checks.addressed(out.recipients)

        def send() -> Awaitable[SendResult]:
            return self._delivery.deliver(
                access, "send_draft", account, out.raw, recipients, out.message_id, keep
            )

        if job is None:
            result = await send()
        else:
            result = await self.outbox.send_directly(job, send)
            # Before the draft goes: it may outlive the send.
            with self._delivery.after_sending(
                access, account, "its job in the outbox is not ended"
            ):
                self.outbox.sent_directly(job)
        # Sent: from here on nothing may fail, or a client would send again.
        with self._delivery.after_sending(access, account, "the draft is still there"):
            await self._calls.delete_draft(account_id, draft_id)
        if out.reference is not None:
            marked = False
            with self._delivery.after_sending(
                access, account, "the original is not marked"
            ):
                marked = await self._delivery.mark_from_draft(
                    access, account_id, out.reference
                )
            result = result.model_copy(update={"original_marked": marked})
        return result

    async def delete_draft(
        self, access: Access, account_id: str, draft_id: str
    ) -> None:
        """For good: a draft is not kept in the trash. Refused while a send
        has the draft."""
        await permitted(self._calls, access, "delete_draft", account_id)
        async with self._held(account_id, draft_id):
            await self._calls.delete_draft(account_id, draft_id)


class _DraftToSend(BaseModel):
    """What makes two ``send_draft`` requests the same, for Idempotency-Key."""

    draft_id: str


class _MessageToQueue(BaseModel):
    """What makes two queued messages the same, for Idempotency-Key."""

    message: OutgoingMessage
    send_at: datetime | None


class _DraftToQueue(BaseModel):
    """What makes two queued drafts the same, for Idempotency-Key."""

    draft_id: str
    send_at: datetime | None
