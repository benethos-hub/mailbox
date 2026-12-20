"""Grant constraints on sending, and the audit of every send (CONCEPT 7.5,
7.7).

A send is allowed when one grant that allows it on the account accepts every
recipient and its send limit is not reached. The limit counts the mails the
user sent from the account in the last 24 hours. Every attempt is recorded,
sent, denied or failed, with its recipients and never its content. A
direct send is on record as ``sending`` before the provider is called, so
a service that stops while the server takes it still counts it.
"""

from __future__ import annotations

import math
from collections.abc import Awaitable, Callable, Sequence
from contextlib import AbstractContextManager, nullcontext
from datetime import datetime, timedelta
from typing import Literal

from benethos_mailbox_common.values import secret

from ....common.clock import utc_now
from ....common.locks import KeyedLocks
from ....common.retention import Retention
from ....common.settable import Settable
from ....data.models import (
    OutboxJob,
    Page,
    SendFilter,
    SendOutcome,
    SendRecord,
    SentMessage,
)
from ....data.storage import SendLogRepository
from ....errors import (
    MailboxServiceError,
    OutcomeUnknownError,
    RecipientNotAllowedError,
    SendLimitError,
)
from ... import paging
from ...activity import SERVICE, ActivityLog, Actor
from ...activity import mailbox as said
from ...rights import Access

WINDOW = timedelta(hours=24)
# Days the audit keeps a record, unless the settings say otherwise. 0
# keeps every record.
KEEP_DAYS = 90
CURSOR = "s_"
# The error of a direct send that ended while the server may have taken
# it: cancelled, or left by a service that stopped.
INTERRUPTED = "interrupted"
# What counts against a send limit: what went out, and what may have,
# a direct send still in progress among it.
COUNTED: tuple[SendOutcome, ...] = ("sending", "sent", "unknown")

Operation = Literal["send_message", "send_draft"]
# What keeps the id of a direct send's record for its Idempotency-Key,
# in the transaction that writes the record.
Keep = Callable[[str], None]


class SendControl:
    def __init__(
        self,
        store: SendLogRepository,
        clock: Callable[[], datetime] = utc_now,
        activity: ActivityLog | None = None,
        days: Settable[int] = KEEP_DAYS,
        transaction: Callable[[], AbstractContextManager[object]] | None = None,
    ) -> None:
        """``days`` is how long a record is kept, 0 for ever. The send
        limit counts a day back, which a whole day of retention covers.
        ``transaction``: one transaction of the store, for a record and
        what its Idempotency-Key keeps of it."""
        self._store = store
        self._transaction = transaction or nullcontext
        self._clock = clock
        self._activity = activity or ActivityLog(clock)
        self._retention = Retention(days)
        # One send at a time per user and account, so two cannot both pass
        # the limit.
        self._locks: KeyedLocks[tuple[str, str]] = KeyedLocks()

    async def queue(
        self,
        access: Access,
        operation: Operation,
        account_id: str,
        recipients: list[str],
        message_id_header: str,
        job_id: str,
    ) -> None:
        """Record a send put into the outbox, if a grant allows sending to
        ``recipients``. The send limit counts when it is sent, not now."""
        async with self._locks.get((access.user_id, account_id)):
            record = self._recorder(access, operation, account_id, recipients, job_id)
            self._allowed(
                access, operation, account_id, recipients, record, count=False
            )
            record("queued", message_id_header=message_id_header)

    def note(self, job: OutboxJob, outcome: SendOutcome, error: str | None) -> None:
        """Record how an outbox job ended where no attempt says it: given
        up, cancelled, or with an outcome that cannot be told."""
        self._add(
            job.user_id,
            job.credential_id,
            job.account_id,
            job.operation,
            job.recipients,
            job.id,
            outcome=outcome,
            error=error,
            message_id_header=job.message_id_header,
        )

    async def send(
        self,
        access: Access,
        operation: Operation,
        account_id: str,
        recipients: list[str],
        action: Callable[[], Awaitable[SentMessage]],
        message_id_header: str,
        job_id: str | None = None,
        keep: Keep | None = None,
    ) -> SentMessage:
        """``action``'s result, if the grants allow sending to
        ``recipients``. Recorded either way, with the outbox job it is an
        attempt of, if any. A direct send is recorded as ``sending``
        before ``action`` runs, then settled. ``keep`` gets the id of
        that record, in the same transaction. Should either fail,
        nothing is sent."""
        async with self._locks.get((access.user_id, account_id)):
            record = self._recorder(access, operation, account_id, recipients, job_id)
            by = Actor.of(access)
            self._allowed(access, operation, account_id, recipients, record)
            if job_id is None:
                # On record before it goes out: a service that stops while
                # the server takes it leaves the row, which counts against
                # the limit and turns ``unknown`` at the next start. An
                # attempt of an outbox job has its job for that.
                with self._transaction():
                    started = record("sending", message_id_header=message_id_header)
                    if keep is not None:
                        keep(started)
                record = self._settler(started, message_id_header)
                # From here on ``record`` settles that record instead of adding one.
            try:
                sent = await action()
            except MailboxServiceError as exc:
                # A direct send whose outcome is unclear may have gone out.
                # An attempt of an outbox job is not: its runner records
                # how the job ends, so the mail counts once.
                unclear = isinstance(exc, OutcomeUnknownError) and job_id is None
                record("unknown" if unclear else "failed", error=exc.code)
                self._activity.record(
                    said.SendFailed(by=by, account_id=account_id, code=exc.code)
                )
                raise
            except Exception:
                # A fault of the service itself: whether a direct send went
                # out is not known, as the outbox's runner says of a job.
                record(
                    "unknown" if job_id is None else "failed", error="internal_error"
                )
                raise
            except BaseException:
                # Cancelled while the server may have taken it. A settle that
                # fails leaves the record ``sending`` for the next start, and
                # the cancellation goes on.
                if job_id is None:
                    with self._activity.fail_quietly(
                        lambda exc: said.NotInAudit(
                            by=by, account_id=account_id, error=exc
                        )
                    ):
                        record("unknown", error=INTERRUPTED)
                raise
            # Sent: from here on nothing may fail, or a client would send again.
            with self._activity.fail_quietly(
                lambda exc: said.NotInAudit(by=by, account_id=account_id, error=exc)
            ):
                record(
                    "sent", refused=sent.refused, message_id_header=message_id_header
                )
            return sent

    def sent_recently(self, user_id: str, account_id: str) -> int:
        """Mails the user sent from the account in the last 24 hours: what
        its send limits count."""
        since = self._clock() - WINDOW
        return len(self._store.sent_since(user_id, account_id, since, outcomes=COUNTED))

    def settle_interrupted(self) -> int:
        """The direct sends a stopped service left ``sending``, made
        ``unknown`` with the error ``interrupted``: whether they went out
        cannot be told. Run once at the start of a service alone on its
        database, before any send: then none of them is still running.
        How many."""
        count = self._store.settle_left("sending", "unknown", INTERRUPTED)
        if count:
            self._activity.record(said.SendsInterrupted(by=SERVICE, count=count))
        return count

    @property
    def days(self) -> int:
        """How long a record is kept, 0 for ever."""
        return self._retention.days

    def purge(self) -> None:
        """Removes the records older than the days to keep."""
        purged = self._retention.purge(self._clock(), self._store.purge)
        if purged:
            self._activity.record(
                said.SendsPurged(by=SERVICE, count=purged.count, before=purged.before)
            )

    def _recorder(
        self,
        access: Access,
        operation: Operation,
        account_id: str,
        recipients: list[str],
        job_id: str | None,
    ) -> Callable[..., str]:
        """What records an outcome of this attempt, and answers the id of
        its record."""

        def record(outcome: SendOutcome, **fields: object) -> str:
            return self._add(
                access.user_id,
                access.credential_id,
                account_id,
                operation,
                recipients,
                job_id,
                outcome=outcome,
                **fields,
            )

        return record

    def _settler(self, record_id: str, message_id_header: str) -> Callable[..., str]:
        """What settles the record ``record_id`` of a direct send with its
        outcome. The record keeps the Message-ID whatever the outcome."""

        def settle(
            outcome: SendOutcome,
            *,
            error: str | None = None,
            refused: Sequence[str] = (),
            message_id_header: str | None = message_id_header,
        ) -> str:
            self._store.settle(
                record_id,
                outcome=outcome,
                error=error,
                refused=refused,
                message_id_header=message_id_header,
            )
            return record_id

        return settle

    def _add(
        self,
        user_id: str,
        credential_id: str | None,
        account_id: str,
        operation: Operation,
        recipients: list[str],
        job_id: str | None,
        **fields: object,
    ) -> str:
        if self._retention.due(self._clock()):
            self.purge()
        record_id = secret.new_id("snd")
        self._store.add(
            SendRecord.model_validate(
                {
                    "id": record_id,
                    "created_at": self._clock(),
                    "user_id": user_id,
                    "credential_id": credential_id,
                    "account_id": account_id,
                    "operation": operation,
                    "recipients": recipients,
                    "outbox_job_id": job_id,
                    **fields,
                }
            )
        )
        return record_id

    def _allowed(
        self,
        access: Access,
        operation: Operation,
        account_id: str,
        recipients: list[str],
        record: Callable[..., str],
        *,
        count: bool = True,
    ) -> None:
        """Raise and record ``denied`` when no grant allows the send. The
        send limit only when ``count``."""
        by = Actor.of(access)
        try:
            self._allow(access, operation, account_id, recipients, count=count)
        except MailboxServiceError as exc:
            record("denied", error=exc.code)
            self._activity.record(
                said.SendLimitReached(
                    by=by,
                    account_id=account_id,
                    reason=exc.message,
                    retry_after=exc.retry_after,
                )
                if isinstance(exc, SendLimitError)
                else said.SendRefused(by=by, account_id=account_id, code=exc.code)
            )
            raise

    def _allow(
        self,
        access: Access,
        operation: Operation,
        account_id: str,
        recipients: list[str],
        *,
        count: bool = True,
    ) -> None:
        limits = access.send_limits(operation, account_id)
        fitting = [
            limit for limit in limits if all(limit.accepts(r) for r in recipients)
        ]
        if not fitting:
            outside = [r for r in recipients if not any(x.accepts(r) for x in limits)]
            raise RecipientNotAllowedError(
                "no grant allows sending to "
                + (", ".join(outside) if outside else "these recipients together")
            )
        caps = [limit.max_per_day for limit in fitting]
        if not count or any(cap is None for cap in caps):
            return
        cap = max(cap for cap in caps if cap is not None)
        now = self._clock()
        # What went out counts, and what may have. A denied or failed
        # attempt sent nothing.
        sent = self._store.sent_since(
            access.user_id, account_id, now - WINDOW, outcomes=COUNTED
        )
        if len(sent) < cap:
            return
        # The next send is possible once enough of the last day's have aged out.
        free_at = sent[len(sent) - cap] + WINDOW
        raise SendLimitError(
            f"{len(sent)} mails sent from this account in 24 hours, "
            f"the grants allow {cap}",
            retry_after=max(1, math.ceil((free_at - now).total_seconds())),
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
        """The audit of every account the caller may audit, or of those of
        ``account_ids`` among them, merged newest first. The audit outlives
        an account: a deleted one is still in it, for a caller whose grant
        names every account. An account the caller may not audit is left
        out without a word, as the lists of messages and changes do."""
        audited = access.among("list_all_sends", self._store.account_ids(), account_ids)
        return self._page(audited, limit, cursor, matching)

    def list_sends(
        self,
        access: Access,
        account_id: str,
        *,
        limit: int,
        cursor: str | None,
        matching: SendFilter | None = None,
    ) -> Page[SendRecord]:
        """The audit of an account, newest first."""
        access.require("list_sends", account_id)
        return self._page([account_id], limit, cursor, matching)

    def _page(
        self,
        account_ids: list[str],
        limit: int,
        cursor: str | None,
        matching: SendFilter | None,
    ) -> Page[SendRecord]:
        before = paging.decode_before(CURSOR, cursor)
        records: list[SendRecord] = []
        for account_id in account_ids:
            records += self._store.list(
                account_id, limit=limit + 1, before=before, matching=matching
            )
        records.sort(key=lambda record: (record.created_at, record.id), reverse=True)
        return paging.page_before(
            records, limit, CURSOR, lambda record: record.created_at
        )
