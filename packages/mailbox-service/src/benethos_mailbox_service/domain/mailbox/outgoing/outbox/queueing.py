"""The outbox: a send put into the account's drafts folder now and handed
to the provider later, at once or at the time asked for. The service
keeps a job that names the draft and a digest of it, never the mail.
The runner in ``runner`` sends what is due, ``queued`` how."""

from __future__ import annotations

import hashlib
from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta
from typing import TypeVar

from benethos_mailbox_common.values import secret

from .....common.clock import utc_now
from .....common.locks import KeyedLocks
from .....common.settable import Settable, value_now
from .....data.mail import compose, outbound
from .....data.models import OutboxJob, OutgoingMessage
from .....data.storage import OutboxRepository
from .....errors import (
    BadRequestError,
    ConflictError,
    MailboxServiceError,
    OutcomeUnknownError,
    StorageError,
)
from .... import changes
from ....accounts import NEEDS, drafts
from ....rights import Access
from ...calls import Calls
from .. import checks
from ..composing import Composer
from ..sending import Operation, SendControl

# How far ahead a send may be asked for.
FURTHEST = timedelta(days=30)
# How far in the past a time asked for still counts as now: clocks differ.
SLACK = timedelta(minutes=1)
# How long an unclear attempt waits before the sent folder is looked into
# again: a provider files its copy a while after it took the message.
UNCLEAR = timedelta(minutes=15)
# How long attempts go on, unless the settings say otherwise.
RETRY_HOURS = 48
# The code of a job whose draft a direct send took.
SENT_DIRECTLY = "sent_directly"

T = TypeVar("T")


def draft_digest(raw: bytes) -> str:
    """What a draft was when queued: a change to it shows in this."""
    return hashlib.sha256(raw).hexdigest()


# The drafts worked on now, by account and draft: one queued, one sent at
# once, one of a job, one replaced or deleted. Read, sent and deleted is
# one step.
DraftsInHand = KeyedLocks[tuple[str, str]]


class Outbox:
    def __init__(
        self,
        calls: Calls,
        composer: Composer,
        sends: SendControl,
        jobs: OutboxRepository,
        clock: Callable[[], datetime] = utc_now,
        retry_hours: Settable[int] = RETRY_HOURS,
        in_hand: DraftsInHand | None = None,
    ) -> None:
        self._calls = calls
        self._composer = composer
        self._sends = sends
        self._jobs = jobs
        self._clock = clock
        # Read when a job is put: a job keeps the end it was given.
        self._retry_hours = retry_hours
        # One queue of a draft at a time: the look for a job that waits
        # with it and the job kept are one step.
        self._in_hand = in_hand or DraftsInHand()

    @property
    def jobs(self) -> OutboxRepository:
        return self._jobs

    @property
    def retry_hours(self) -> int:
        """How long a job put now is tried."""
        return value_now(self._retry_hours)

    async def queue_message(
        self,
        access: Access,
        account_id: str,
        message: OutgoingMessage,
        send_at: datetime | None,
    ) -> OutboxJob:
        """Compose the message as for a send, keep it as a draft and queue
        it. The draft holds a reply's reference, so the original is marked
        once it is sent."""
        checks.require(access, "send_message", account_id, message)
        await self._calls.require(account_id, NEEDS["send_draft"])
        now = self._clock()
        due = self._due(send_at, now)
        message = await self._composer.with_sources(access, account_id, message)
        composed = await self._composer.make(access, account_id, message, draft=True)
        recipients = checks.addressed(composed.message.recipients())

        async def place() -> tuple[str, bytes]:
            saved = await self._calls.call(
                account_id, lambda p: drafts(p).save_draft(composed.raw, None)
            )
            draft_id = (await self._calls.published_one(account_id, saved)).id
            # The draft as the provider gives it back: one that renders a
            # draft anew differs from what was composed.
            return draft_id, await self._stored(account_id, draft_id)

        return await self._queue(
            access,
            "send_message",
            account_id,
            recipients,
            composed.message_id,
            (now, due, send_at),
            place,
        )

    async def queue_draft(
        self,
        access: Access,
        account_id: str,
        draft_id: str,
        send_at: datetime | None,
    ) -> OutboxJob:
        """Queue a draft as it is stored. A draft another job waits with is
        a conflict."""
        access.require("send_draft", account_id)
        await self._calls.require(account_id, NEEDS["send_draft"])
        now = self._clock()
        due = self._due(send_at, now)
        async with self._in_hand.get((account_id, draft_id)):
            if any(
                job.account_id == account_id and job.draft_id == draft_id
                for job in self._jobs.open()
            ):
                raise ConflictError("this draft waits in the outbox already")
            account = self._calls.record(account_id)
            stored = await self._stored(account_id, draft_id)
            out = outbound.outgoing(stored, now, compose.new_message_id(account.email))
            recipients = checks.addressed(out.recipients)

            async def place() -> tuple[str, bytes]:
                return draft_id, stored

            return await self._queue(
                access,
                "send_draft",
                account_id,
                recipients,
                out.message_id,
                (now, due, send_at),
                place,
            )

    def waiting(self, account_id: str, draft_id: str) -> OutboxJob | None:
        """The job a draft about to be sent at once only waits with, None
        without one. Refused for a draft whose job handed it to the mail
        server already, or may have."""
        found = None
        for job in self._jobs.open():
            if (job.account_id, job.draft_id) != (account_id, draft_id):
                continue
            if job.state != "queued" or job.unclear_since is not None:
                raise ConflictError("the outbox sends this draft already")
            found = job
        return found

    async def send_directly(
        self, job: OutboxJob, send: Callable[[], Awaitable[T]]
    ) -> T:
        """``send`` hands the draft of the waiting ``job`` to the provider.
        The job counts as one that may have gone out before the provider is
        called, so whatever ends the send early, the job looks into the
        sent folder before it sends, and the mail does not go out twice. A
        send that failed for certain leaves the job as it was. One that
        went out is ended by ``sent_directly``."""
        now = self._clock()
        marked = job.model_copy(
            update={"unclear_since": now, "due_at": max(job.due_at, now + UNCLEAR)}
        )
        if not self._jobs.update(marked, was="queued"):
            # Refused when it was taken since. When it ended, none waits.
            self.waiting(job.account_id, job.draft_id)
            return await send()
        try:
            return await send()
        except OutcomeUnknownError as exc:
            self._jobs.update(
                marked.model_copy(update={"last_error": exc.code}), was="queued"
            )
            raise
        except StorageError:
            raise  # the database failed, not the send: it may be out
        except MailboxServiceError:
            self._jobs.update(job, was="queued")
            raise

    def sent_directly(self, job: OutboxJob) -> None:
        """The draft of the waiting ``job`` went out by a direct send: the
        job ends as cancelled, whatever becomes of the draft."""
        ended = job.model_copy(
            update={
                "state": "cancelled",
                "last_error": SENT_DIRECTLY,
                "finished_at": self._clock(),
            }
        )
        if self._jobs.update(ended, was="queued"):
            self._sends.note(ended, "cancelled", SENT_DIRECTLY)
            self._calls.changed(changes.SendCancelled(job.account_id, job.id))

    async def stored(self, account_id: str, draft_id: str) -> bytes:
        """The draft as the provider holds it now."""
        return await self._stored(account_id, draft_id)

    async def _stored(self, account_id: str, draft_id: str) -> bytes:
        return await self._calls.on_message(
            account_id, draft_id, lambda p, native: drafts(p).get_draft(native)
        )

    async def _queue(
        self,
        access: Access,
        operation: Operation,
        account_id: str,
        recipients: list[str],
        message_id: str,
        when: tuple[datetime, datetime, datetime | None],
        place: Callable[[], Awaitable[tuple[str, bytes]]],
    ) -> OutboxJob:
        """Check the grants and record the send as queued, then ``place``
        the draft, then keep the job. A grant that refuses leaves no draft
        behind. ``when`` is now, when it is due and the time asked for."""
        now, due, send_at = when
        job = OutboxJob(
            id=secret.new_id("obx"),
            account_id=account_id,
            user_id=access.user_id,
            credential_id=access.credential_id,
            operation=operation,
            draft_id="",
            digest="",
            message_id_header=message_id,
            recipients=recipients,
            state="queued",
            due_at=due,
            expires_at=due + timedelta(hours=self.retry_hours),
            send_at=send_at,
            created_at=now,
        )
        await self._sends.queue(
            access, operation, account_id, recipients, message_id, job.id
        )
        try:
            draft_id, stored = await place()
        except MailboxServiceError as exc:
            self._sends.note(job, "failed", exc.code)
            raise
        job = job.model_copy(
            update={"draft_id": draft_id, "digest": draft_digest(stored)}
        )
        self._jobs.add(job)
        return job

    def _due(self, send_at: datetime | None, now: datetime) -> datetime:
        """When a job asked for ``send_at`` is due: at once without one."""
        if send_at is None:
            return now
        if send_at.tzinfo is None:
            raise BadRequestError("send_at needs a time zone")
        if send_at < now - SLACK:
            raise BadRequestError("send_at lies in the past", "send_at")
        if send_at > now + FURTHEST:
            raise BadRequestError(
                f"send_at lies more than {FURTHEST.days} days ahead", "send_at"
            )
        return max(send_at, now)
