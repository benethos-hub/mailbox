"""Idempotency-Key (CONCEPT 6.4): a retried request returns the first
result instead of running again. What matters for sending, which cannot be
taken back.

A key counts per account and user for 24 hours: two users may send the
same key without meeting. The same key with a different request is a
conflict. Requests with the same key run one after the other, so a retry
that arrives while the first is still sending waits for its result. A
request that fails stores nothing: it may be tried again.

A direct send is the exception. Its key keeps the record of the send in
the audit of sends, written with it before the mail server is called. A
retry that finds no result answers from that record: sent, it answers
the send, and an outcome that cannot be told it answers as such. Neither
sends again. A send that failed or was denied sent nothing and runs
anew.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import replace
from datetime import datetime, timedelta
from typing import TypeVar

from pydantic import BaseModel

from ....common.clock import utc_now
from ....common.locks import KeyedLocks
from ....data.models import SendResult
from ....data.storage import IdempotencyRepository, SendLogRepository, StoredResult
from ....errors import IdempotencyConflictError, OutcomeUnknownError
from ...activity import SERVICE, ActivityLog
from ...activity import mailbox as said
from ..fingerprint import fingerprint
from .sending import Keep

R = TypeVar("R", bound=BaseModel)

KEEP = timedelta(hours=24)


class Idempotency:
    def __init__(
        self,
        store: IdempotencyRepository,
        sends: SendLogRepository,
        clock: Callable[[], datetime] = utc_now,
        activity: ActivityLog | None = None,
    ) -> None:
        """``sends``: the audit of sends, which a key of a direct send
        points into."""
        self._store = store
        self._sends = sends
        self._clock = clock
        self._activity = activity or ActivityLog(clock)
        self._locks: KeyedLocks[tuple[str, str, str]] = KeyedLocks()

    async def run(
        self,
        account_id: str,
        key: str | None,
        operation: str,
        request: BaseModel,
        action: Callable[[], Awaitable[R]],
        result_type: type[R],
        *,
        user_id: str,
    ) -> R:
        """``action``'s result, or the stored one for a key the same user
        sent before. Another user's result is never handed out."""
        if key is None:
            return await action()
        asked = fingerprint(operation, request)
        async with self._locks.get((account_id, user_id, key)):
            now = self._clock()
            stored = self._stored(account_id, user_id, key, operation, asked)
            if stored is not None and stored.result is not None:
                return self._replayed(account_id, operation, stored.result, result_type)
            result = await action()
            self._put(
                account_id,
                user_id,
                key,
                StoredResult(operation, asked, None, now),
                result,
            )
            return result

    async def send(
        self,
        account_id: str,
        key: str | None,
        operation: str,
        request: BaseModel,
        action: Callable[[Keep | None], Awaitable[SendResult]],
        *,
        user_id: str,
    ) -> SendResult:
        """``run`` for a direct send: ``action`` gets what keeps the id
        of its record in the audit of sends for the key. A retry that
        finds no result answers from that record."""
        if key is None:
            return await action(None)
        asked = fingerprint(operation, request)
        async with self._locks.get((account_id, user_id, key)):
            now = self._clock()
            stored = self._stored(account_id, user_id, key, operation, asked)
            if stored is not None and stored.result is not None:
                return self._replayed(account_id, operation, stored.result, SendResult)
            if stored is not None and stored.send_id is not None:
                answer = self._from_record(stored.send_id)
                if answer is not None:
                    self._activity.record(
                        said.Replayed(
                            by=SERVICE, account_id=account_id, operation=operation
                        )
                    )
                    return answer
            waiting = StoredResult(operation, asked, None, now)

            def keep(send_id: str) -> None:
                nonlocal waiting
                waiting = replace(waiting, send_id=send_id)
                self._store.put(account_id, user_id, key, waiting)

            result = await action(keep)
            self._put(account_id, user_id, key, waiting, result)
            return result

    def _stored(
        self, account_id: str, user_id: str, key: str, operation: str, asked: str
    ) -> StoredResult | None:
        """What the key holds, after the keys older than a day are gone.
        A different request under it is a conflict."""
        self._store.purge(self._clock() - KEEP)
        stored = self._store.get(account_id, user_id, key)
        if stored is not None and (stored.operation, stored.request_hash) != (
            operation,
            asked,
        ):
            raise IdempotencyConflictError(
                "this Idempotency-Key was used with a different request"
            )
        return stored

    def _replayed(
        self, account_id: str, operation: str, result: str, result_type: type[R]
    ) -> R:
        self._activity.record(
            said.Replayed(by=SERVICE, account_id=account_id, operation=operation)
        )
        return result_type.model_validate_json(result)

    def _from_record(self, send_id: str) -> SendResult | None:
        """The answer the record of a send gives a retry, None where
        nothing went out and the retry sends anew."""
        record = self._sends.get(send_id)
        if record is None or record.outcome not in ("sent", "sending", "unknown"):
            return None
        if record.outcome != "sent" or record.message_id_header is None:
            raise OutcomeUnknownError(
                "an earlier request with this Idempotency-Key may have sent "
                "the message, and whether it went out cannot be told: it is "
                "not sent again"
            )
        return SendResult(
            message_id_header=record.message_id_header,
            refused=record.refused,
        )

    def _put(
        self,
        account_id: str,
        user_id: str,
        key: str,
        stored: StoredResult,
        result: BaseModel,
    ) -> None:
        """Keep ``result`` for the key, in ``stored``. Done, e.g. sent: the
        result goes to the caller even when it cannot be stored, or the
        caller would take it for a failure."""
        with self._activity.fail_quietly(
            lambda exc: said.ResultNotKept(
                by=SERVICE, account_id=account_id, operation=stored.operation, error=exc
            )
        ):
            self._store.put(
                account_id,
                user_id,
                key,
                replace(stored, result=result.model_dump_json()),
            )
