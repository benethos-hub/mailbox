"""Sending a job of the outbox: its draft read and checked, handed to the
provider as an attempt of the job, the draft deleted once it went out
with its copy, and a copy that failed made again later."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

import anyio

from .....data.mail import outbound
from .....data.models import Account, OutboxJob, SendResult
from .....errors import MailboxServiceError, NotFoundError, StorageError
from .... import changes
from ....accounts import drafts, finds_sent, keeps_sent
from ....activity import OUTBOX
from ....rights import Access
from ...calls import Calls
from .. import checks
from ..delivering import Delivery
from .queueing import DraftsInHand, draft_digest

# The change each end of a job without a send makes.
ENDED: dict[str, type[changes.SendEnded]] = {
    "failed": changes.SendFailed,
    "unknown": changes.SendUnknown,
    "cancelled": changes.SendCancelled,
}


@dataclass(frozen=True, slots=True)
class Prepared:
    """A job's draft as it goes out: the bytes, who gets it, the reference
    a reply or forward keeps, and the account it goes from."""

    account: Account
    raw: bytes
    recipients: list[str]
    reference: str | None


class DraftChangedError(Exception):
    """The draft of a job is no longer the one that was queued."""


class QueuedSend:
    def __init__(self, calls: Calls, delivery: Delivery, in_hand: DraftsInHand) -> None:
        self._calls = calls
        self._delivery = delivery
        self._in_hand = in_hand

    def hold(self, job: OutboxJob) -> anyio.Lock:
        """The job's draft for one step of the job: nothing else sends or
        queues it meanwhile."""
        return self._in_hand.get((job.account_id, job.draft_id))

    async def draft(self, job: OutboxJob) -> bytes:
        """The job's draft as the provider holds it now."""
        return await self._calls.on_message(
            job.account_id, job.draft_id, lambda p, native: drafts(p).get_draft(native)
        )

    async def prepare(self, job: OutboxJob, at: datetime) -> Prepared:
        """The draft read and made ready to go out, dated ``at``, with the
        job's Message-ID. Nothing is recorded: nothing went out.
        ``DraftChangedError`` for a draft changed since it was queued,
        before anything is made of it: a mail client may have made one of
        it that cannot be sent."""
        stored = await self.draft(job)
        if draft_digest(stored) != job.digest:
            raise DraftChangedError
        out = outbound.outgoing(stored, at, job.message_id_header)
        return Prepared(
            self._calls.record(job.account_id),
            out.raw,
            checks.addressed(out.recipients),
            out.reference,
        )

    async def deliver(
        self, access: Access, job: OutboxJob, prepared: Prepared
    ) -> tuple[SendResult, str | None]:
        """Hand the draft to the provider as an attempt of the job. Once
        it went out, nothing here fails: the draft goes when its copy is
        there, a reply or forward marks its original. Why no copy is in
        the sent folder, None when it is."""
        account = prepared.account
        result, copy_error = await self._delivery.deliver_job(
            access,
            job.operation,
            account,
            prepared.raw,
            prepared.recipients,
            job.message_id_header,
            job.id,
        )
        if copy_error is None:
            with self._delivery.after_sending(
                access, account, "the draft is still there"
            ):
                await self._calls.delete_draft(job.account_id, job.draft_id)
        if prepared.reference is not None:
            with self._delivery.after_sending(
                access, account, "the original is not marked"
            ):
                await self._delivery.mark_from_draft(
                    access, job.account_id, prepared.reference
                )
        return result, copy_error

    async def find_sent(self, job: OutboxJob) -> bool:
        """Whether the sent folder holds the job's message.
        ``NotSupportedError`` where the account cannot look."""
        return await self._calls.call(
            job.account_id, lambda p: finds_sent(p).find_sent(job.message_id_header)
        )

    async def found(self, job: OutboxJob) -> None:
        """The job's message went out after all: its draft goes, and the
        change feed hears of the send. The send stands whatever the draft
        does: one already gone is what deleting it would make, one that
        cannot be deleted now stays and is logged."""
        try:
            await self._calls.delete_draft(job.account_id, job.draft_id)
        except StorageError:
            raise
        except MailboxServiceError as exc:
            # A draft gone already is what deleting it would have made.
            if not isinstance(exc, NotFoundError):
                self._delivery.sent_but(
                    OUTBOX,
                    self._calls.record(job.account_id),
                    "the draft is still there",
                    exc,
                )
        self._calls.changed(changes.MessageSent(job.account_id, job.message_id_header))

    def ended(self, job: OutboxJob) -> None:
        """The change feed hears of a job that ended without going out."""
        change = ENDED.get(job.state)
        if change is not None:
            self._calls.changed(change(job.account_id, job.id))

    async def keep_copy(self, job: OutboxJob, sent_at: datetime) -> bool:
        """The copy in the sent folder made again from the draft, as it
        went out at ``sent_at``, then the draft deleted. False for a draft
        changed since: it is no longer what went out, so no copy is made
        of it and it stays."""
        stored = await self.draft(job)
        if draft_digest(stored) != job.digest:
            return False
        out = outbound.outgoing(stored, sent_at, job.message_id_header)
        await self._calls.call(
            job.account_id, lambda p: keeps_sent(p).keep_sent(out.raw)
        )
        await self._calls.delete_draft(job.account_id, job.draft_id)
        return True
