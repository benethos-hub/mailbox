"""The jobs of the outbox as callers see them: listed, read and cancelled.

Whoever may send from an account sees and cancels the jobs they queued
there. Whoever may audit its sends (``list_sends``) sees every job of
it, and whoever may change the account (``update_account``, in
``accounts.manage``) sees and cancels every job of it: so an agent that
queues too much can be stopped. A job another caller may not see is not found.
A job whose earlier attempt may have gone out ends as ``unknown`` when
cancelled: it stops, and nothing tells whether the mail is out.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime

from .....common.clock import utc_now
from .....common.retention import Retention
from .....data.models import OutboxJob, OutboxState, Page
from .....data.storage import OutboxRepository
from .....errors import ConflictError, ForbiddenError, missing
from .... import changes, paging
from ....rights import Access, connection_of
from ...calls import Calls
from ..sending import SendControl

CURSOR = "o_"
CANCELLED = "cancelled_by_user"


class OutboxJobs:
    def __init__(
        self,
        calls: Calls,
        sends: SendControl,
        jobs: OutboxRepository,
        clock: Callable[[], datetime] = utc_now,
    ) -> None:
        self._calls = calls
        self._sends = sends
        self._jobs = jobs
        self._clock = clock
        # Ended jobs are kept as long as the audit of sends keeps a record.
        self._retention = Retention(lambda: sends.days)

    def purge(self) -> None:
        """Remove the ended jobs older than the days to keep, when due: at
        the first call, then at most once an hour. Jobs that wait stay."""
        now = self._clock()
        if self._retention.due(now):
            self._retention.purge(now, self._jobs.purge)

    def list_outbox(
        self,
        access: Access,
        account_id: str,
        *,
        limit: int,
        cursor: str | None,
        state: OutboxState | None = None,
    ) -> Page[OutboxJob]:
        """The jobs of the account the caller may see, newest first."""
        whose = self._whose(access, account_id)
        found = self._jobs.list(
            account_id,
            limit=limit + 1,
            before=paging.decode_before(CURSOR, cursor),
            user_id=whose,
            state=state,
        )
        return paging.page_before(found, limit, CURSOR, lambda job: job.created_at)

    def get_outbox_job(self, access: Access, account_id: str, job_id: str) -> OutboxJob:
        """One job, if the caller may see it."""
        whose = self._whose(access, account_id)
        job = self._find(account_id, job_id)
        if whose is not None and job.user_id != whose:
            raise missing("outbox job", job_id)
        return job

    def cancel_send(self, access: Access, account_id: str, job_id: str) -> OutboxJob:
        """Cancel a job that waits. Its draft stays. A job already being
        sent, or ended, is a conflict. A job whose earlier attempt may
        have gone out ends as ``unknown``: it is not sent again, and the
        send limit counts it."""
        job = self.get_outbox_job(access, account_id, job_id)
        own = job.user_id == access.user_id and access.allows("cancel_send", account_id)
        if not (own or access.allows("update_account", account_id)):
            raise ForbiddenError("only who queued it or manages the account cancels it")
        if job.state != "queued":
            raise ConflictError(f"the send is {job.state}, not waiting")
        ended = self._cancel(job)
        if ended is None:
            raise ConflictError("the send is being sent now")
        return ended

    def cancel_connection(self, user_id: str, credential: str | None = None) -> int:
        """Cancel the jobs ``user_id`` queued through a connection that
        wait, by the way ``cancel_send`` goes: those of ``credential``,
        or of every connection when None. How many. The connection
        ended, so what it left to be done goes no more. A job in an
        attempt now gets a stop mark: the runner ends it once the attempt
        did not send, instead of letting it wait. It is not counted."""
        cancelled = 0
        for job in self._jobs.open():
            through = job.credential_id or ""
            if job.user_id != user_id or job.state not in ("queued", "sending"):
                continue
            if through != credential and not (
                credential is None and connection_of(through) is not None
            ):
                continue
            if job.state == "sending":
                marked = job.model_copy(update={"last_error": CANCELLED})
                self._jobs.update(marked, was="sending")
            elif self._cancel(job) is not None:
                cancelled += 1
        return cancelled

    def _cancel(self, job: OutboxJob) -> OutboxJob | None:
        """``job`` ended as cancelled, None when it is no longer waiting."""
        unclear = job.unclear_since is not None
        ended = job.model_copy(
            update={
                "state": "unknown" if unclear else "cancelled",
                "last_error": CANCELLED,
                "finished_at": self._clock(),
            }
        )
        if not self._jobs.update(ended, was="queued"):
            return None
        self._sends.note(ended, "unknown" if unclear else "cancelled", CANCELLED)
        change = changes.SendUnknown if unclear else changes.SendCancelled
        self._calls.changed(change(job.account_id, job.id))
        return ended

    def _whose(self, access: Access, account_id: str) -> str | None:
        """Whose jobs the caller sees: None for every one, else its own."""
        if access.allows("list_sends", account_id) or access.allows(
            "update_account", account_id
        ):
            return None
        access.require("list_outbox", account_id)
        return access.user_id

    def _find(self, account_id: str, job_id: str) -> OutboxJob:
        job = self._jobs.get(job_id)
        if job.account_id != account_id:
            raise missing("outbox job", job_id)
        return job
