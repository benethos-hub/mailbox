"""The runner of the outbox: in rounds a few seconds apart it sends what
is due, one job per account at a time, the earliest due first.

A job is sent with the rights of the user who queued it, read anew for
each attempt: a right taken away, a token revoked or a user gone ends
it. A draft deleted or changed in a mail client since cancels it: only
what was queued goes out. A server that is away or busy, a refused
sign-in and a reached send limit wait for the next attempt, until the
job's time is up. Any other refusal ends it. A job sent whose copy in
the sent folder failed keeps its draft until the copy is made again."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta

import anyio

from .....common.clock import utc_now
from .....data.models import OutboxJob, OutboxState, SendOutcome
from .....errors import (
    MailboxServiceError,
    NotFoundError,
    NotSupportedError,
    OutcomeUnknownError,
    ProviderAuthError,
    ProviderUnavailableError,
    SendLimitError,
    StorageError,
)
from ....activity import OUTBOX, ActivityLog, system
from ....activity import mailbox as said
from ....rights import Access
from ....rounds import rounds
from ..sending import INTERRUPTED, SendControl
from .jobs import CANCELLED
from .queued import DraftChangedError, Prepared, QueuedSend
from .queueing import UNCLEAR, Outbox

# Seconds between two rounds.
POLL = 5.0
# Seconds to the next attempt after the first, second, ... failed one.
STEPS = (60, 120, 300, 900)
# Seconds between attempts after those, and while a sign-in is refused.
LATER = 1800
# The codes of a job whose draft was deleted or changed after it was queued.
DRAFT_GONE = "draft_gone"
DRAFT_CHANGED = "draft_changed"
# The code of a job whose time was up before it could be tried.
EXPIRED = "expired"
# The code of a job whose sent copy could not be made.
NO_COPY = "no_sent_copy"
# How the end of a job stands in the audit of sends.
NOTED: dict[OutboxState, SendOutcome] = {
    "failed": "failed",
    "cancelled": "cancelled",
    "unknown": "unknown",
}

AccessFor = Callable[[OutboxJob], Access | None]
Sleep = Callable[[float], Awaitable[None]]


class OutboxRunner:
    def __init__(
        self,
        outbox: Outbox,
        queued: QueuedSend,
        sends: SendControl,
        access_for: AccessFor,
        clock: Callable[[], datetime] = utc_now,
        sleep: Sleep = anyio.sleep,
        activity: ActivityLog | None = None,
        purge: Callable[[], None] = lambda: None,
    ) -> None:
        """``access_for`` gives what the user who queued a job may do now,
        None when that user or its token is gone. ``purge`` removes the
        ended jobs that are due to go, called each round."""
        self._jobs = outbox.jobs
        self._queued = queued
        self._sends = sends
        self._access_for = access_for
        self._clock = clock
        self._sleep = sleep
        self._activity = activity or ActivityLog(clock)
        self._purge = purge

    async def run(self) -> None:
        """Until cancelled. A failure ends a round, never the runner."""
        await rounds(
            self.send_due,
            pause=POLL,
            sleep=self._sleep,
            activity=self._activity,
            by=OUTBOX,
        )

    async def recover(self) -> None:
        """A job still sending when no attempt holds it, after the service
        stopped or a round failed on the database, may have gone out or
        not: its outcome is looked into as any unclear one."""
        now = self._clock()
        for job in self._jobs.open():
            if job.state == "sending":
                await self._alone(self._unclear(job, INTERRUPTED, now))

    async def send_due(self) -> None:
        """One round: per account the earliest job, if it is due. The
        rounds run one after another, so no attempt holds a job when one
        begins: a job still sending is looked into first."""
        await self.recover()
        self._purge()
        now = self._clock()
        seen: set[str] = set()
        for job in self._jobs.open():
            if job.account_id in seen:
                continue
            seen.add(job.account_id)
            if job.due_at <= now:
                await self._alone(self._due(job, now))

    async def _alone(self, step: Awaitable[None]) -> None:
        """One job's step. Its failure is recorded and holds up no other
        job. A failure of the service's database ends the round: it
        fails for every job alike."""
        try:
            await step
        except StorageError:
            raise
        except Exception as exc:
            self._activity.record(system.RoundFailed(by=OUTBOX, error=exc))

    async def _due(self, job: OutboxJob, now: datetime) -> None:
        if job.state == "copying":
            await self._copy(job, now)
            return
        hold = self._queued.hold(job)
        if hold.locked():
            # A direct send has the draft now, and ends or marks its job, or
            # a caller changes it: the next round looks again.
            return
        async with hold:
            await self._taken_up(self._jobs.get(job.id), now)

    async def _taken_up(self, job: OutboxJob, now: datetime) -> None:
        """A job as it stands once its draft is held: a direct send may
        have ended it, or put its time off, since the round read it."""
        if job.state != "queued" or job.due_at > now:
            return
        if now <= job.expires_at:
            await self._attempt(job, now)
        elif job.unclear_since is None:
            # The service was away past the job's time: not sent late.
            self._end(job, "failed", EXPIRED, note=True)
        else:
            await self._last_look(job, now)

    async def _attempt(self, job: OutboxJob, now: datetime) -> None:
        access = self._access_for(job)
        if access is None and job.unclear_since is None:
            self._end(job, "failed", "forbidden", note=True)
            return
        taken = job.model_copy(
            update={"state": "sending", "attempts": job.attempts + 1}
        )
        if not self._jobs.update(taken, was="queued"):
            return
        if taken.unclear_since is not None:
            # Looked into before the rights count: a job that may have
            # gone out never ends unseen.
            if not await self._looked(taken, now):
                return
            taken = taken.model_copy(update={"unclear_since": None})
        if access is None:
            # Not in the sent folder, and it may still have gone out.
            self._end(taken, "unknown", "forbidden", note=True)
            return
        prepared = await self._prepared(taken, now)
        if prepared is not None:
            await self._deliver(access, taken, prepared, now)

    async def _deliver(
        self, access: Access, taken: OutboxJob, prepared: Prepared, now: datetime
    ) -> None:
        """Send the job, taken as sending, and end it as its outcome says."""
        try:
            _, copy_error = await self._queued.deliver(access, taken, prepared)
        except OutcomeUnknownError as exc:
            await self._unclear(taken, exc.code, now)
        except StorageError:
            # The service's database failed, not the send: the job stays
            # sending and is looked into as an unclear one, so it is never
            # sent twice and never ended for it.
            raise
        except MailboxServiceError as exc:
            self._refused(taken, exc, now)
        except Exception:
            # A fault of the service itself: whether it went out is not
            # known, so it is not sent again.
            self._end(taken, "unknown", "internal_error", note=True)
            raise
        else:
            self._went_out(taken, copy_error, now)

    async def _prepared(self, job: OutboxJob, now: datetime) -> Prepared | None:
        """The job's draft made ready to go out, None when the job ended:
        a draft deleted or changed in a mail client cancels it."""
        try:
            return await self._queued.prepare(job, now)
        except NotFoundError:
            self._end(job, "cancelled", DRAFT_GONE, note=True)
        except DraftChangedError:
            # What goes out is only what was queued.
            self._end(job, "cancelled", DRAFT_CHANGED, note=True)
        except StorageError:
            raise  # the database failed, not the draft: as in _attempt
        except ProviderAuthError as exc:
            self._again(job, exc.code, now, LATER)
        except ProviderUnavailableError as exc:
            # A server away while the draft is read waits as a send does.
            self._again(job, exc.code, now)
        except MailboxServiceError as exc:
            self._end(job, "failed", exc.code, note=True)
        return None

    async def _unclear(self, job: OutboxJob, code: str, now: datetime) -> None:
        """An attempt whose outcome cannot be told. Found in the sent folder,
        it went out. An account that cannot look ends it as unknown: it is
        never sent twice. Else it is looked for again after a while, and
        sent anew only when it is not there then."""
        try:
            found = await self._find(job)
        except StorageError:
            raise
        except MailboxServiceError:
            found = False  # a look that failed: not found yet
        if found is None:
            self._end(job, "unknown", code, note=True)
        elif found:
            await self._was_sent(job, job.unclear_since or now)
        else:
            self._looks_later(job, code, now)

    async def _looked(self, job: OutboxJob, now: datetime) -> bool:
        """For a job with an unclear attempt: whether it may be sent now,
        because the sent folder still does not hold it. A look that
        failed tells nothing: the job is looked into again later."""
        try:
            found = await self._find(job)
        except StorageError:
            raise
        except MailboxServiceError as exc:
            self._looks_later(job, exc.code, now)
            return False
        if found is None:
            self._end(job, "unknown", job.last_error, note=True)
            return False
        if found:
            await self._was_sent(job, job.unclear_since or now)
            return False
        return True

    async def _last_look(self, job: OutboxJob, now: datetime) -> None:
        """A job with an unclear attempt whose time is up: found in the
        sent folder it went out, else its outcome cannot be told. Taken as
        sending first, so no cancel ends it while the runner looks."""
        taken = job.model_copy(update={"state": "sending"})
        if not self._jobs.update(taken, was="queued"):
            return
        try:
            found = await self._find(taken)
        except StorageError:
            raise
        except MailboxServiceError:
            found = False
        if found:
            await self._was_sent(taken, taken.unclear_since or now)
        else:
            self._end(taken, "unknown", EXPIRED, note=True)

    async def _find(self, job: OutboxJob) -> bool | None:
        """Whether the sent folder holds the job's message, None where the
        account cannot look. A look that fails raises its error."""
        try:
            return await self._queued.find_sent(job)
        except NotSupportedError:
            return None

    def _looks_later(self, job: OutboxJob, code: str, now: datetime) -> None:
        """The job with an unclear attempt waits, to be looked for again."""
        if self._stopped(job, unclear=True):
            return
        self._stored(
            job.model_copy(
                update={
                    "state": "queued",
                    "unclear_since": job.unclear_since or now,
                    "due_at": now + UNCLEAR,
                    "last_error": code,
                }
            ),
            was=job.state,
        )
        self._waits(job, code, int(UNCLEAR.total_seconds()))

    async def _was_sent(self, job: OutboxJob, at: datetime) -> None:
        """The job's message went out after all."""
        await self._queued.found(job)
        self._sends.note(job, "sent", None)
        self._end(job, "sent", None, at=at)

    def _refused(self, job: OutboxJob, exc: MailboxServiceError, now: datetime) -> None:
        """An attempt that did not send, as the audit of sends has it."""
        if isinstance(exc, SendLimitError):
            self._again(job, exc.code, now, exc.retry_after)
        elif isinstance(exc, ProviderAuthError):
            self._again(job, exc.code, now, LATER)
        elif isinstance(exc, ProviderUnavailableError):
            self._again(job, exc.code, now)
        else:
            self._end(job, "failed", exc.code)

    def _went_out(self, job: OutboxJob, copy_error: str | None, now: datetime) -> None:
        if copy_error is None:
            self._end(job, "sent", None, at=now)
            return
        self._stored(
            job.model_copy(
                update={
                    "state": "copying",
                    "finished_at": now,
                    "due_at": now + timedelta(seconds=STEPS[0]),
                    "last_error": NO_COPY,
                }
            ),
            was="sending",
        )

    async def _copy(self, job: OutboxJob, now: datetime) -> None:
        sent_at = job.finished_at or now
        try:
            async with self._queued.hold(job):
                kept = await self._queued.keep_copy(job, sent_at)
        except (NotSupportedError, NotFoundError):
            # Nowhere to keep one, or its owner deleted the draft since:
            # another try finds no more.
            self._end(job, "sent", NO_COPY, at=sent_at, was="copying", told=True)
        except MailboxServiceError as exc:
            due = now + timedelta(seconds=self._step(job.attempts))
            if due > job.expires_at:
                self._end(job, "sent", NO_COPY, at=sent_at, was="copying", told=True)
                return
            self._stored(
                job.model_copy(
                    update={
                        "due_at": due,
                        "attempts": job.attempts + 1,
                        "last_error": exc.code,
                    }
                ),
                was="copying",
            )
        else:
            code = None if kept else NO_COPY
            self._end(job, "sent", code, at=sent_at, was="copying", told=not kept)

    def _again(
        self, job: OutboxJob, code: str, now: datetime, seconds: int | None = None
    ) -> None:
        """The job waits for its next attempt, unless its time is up."""
        wait = seconds if seconds is not None else self._step(job.attempts)
        due = now + timedelta(seconds=wait)
        if self._stopped(job, unclear=job.unclear_since is not None):
            return
        if due > job.expires_at:
            self._end(job, "failed", code, note=True)
            return
        self._stored(
            job.model_copy(
                update={"state": "queued", "due_at": due, "last_error": code}
            ),
            was="sending",
        )
        self._waits(job, code, wait)

    def _stopped(self, job: OutboxJob, *, unclear: bool) -> bool:
        """Whether the connection that queued ``job`` ended during its
        attempt: the job then ends, ``unknown`` where it may have gone
        out, else ``cancelled``, instead of waiting for another."""
        stored = self._jobs.get(job.id)
        if stored.state != job.state or stored.last_error != CANCELLED:
            return False
        state: OutboxState = "unknown" if unclear else "cancelled"
        self._end(job, state, CANCELLED, was=job.state, note=True)
        return True

    def _waits(self, job: OutboxJob, code: str, wait: int) -> None:
        self._activity.record(
            said.OutboxRetry(
                by=OUTBOX,
                account_id=job.account_id,
                job_id=job.id,
                code=code,
                seconds=wait,
            )
        )

    @staticmethod
    def _step(attempts: int) -> int:
        """Seconds to the next attempt after ``attempts`` failed ones."""
        return STEPS[attempts - 1] if 0 < attempts <= len(STEPS) else LATER

    def _end(
        self,
        job: OutboxJob,
        state: OutboxState,
        code: str | None,
        *,
        at: datetime | None = None,
        was: OutboxState | None = None,
        note: bool = False,
        told: bool = False,
    ) -> None:
        """The job ends in ``state``. ``note`` records it in the audit of
        sends, where no attempt says so. Every end but a plain send is in
        the log, as is a send without its copy (``told``)."""
        ended = job.model_copy(
            update={
                "state": state,
                "last_error": code,
                "finished_at": at or self._clock(),
            }
        )
        if not self._stored(ended, was=was or job.state):
            return
        if note and state in NOTED:
            self._sends.note(ended, NOTED[state], code)
        self._queued.ended(ended)
        if state != "sent" or told:
            self._activity.record(
                said.OutboxEnded(
                    by=OUTBOX,
                    account_id=job.account_id,
                    job_id=job.id,
                    state=state,
                    code=code or "",
                )
            )

    def _stored(self, job: OutboxJob, *, was: OutboxState) -> bool:
        return self._jobs.update(job, was=was)
