"""The audit of sends (CONCEPT 7.7). It only stores. The domain decides
what a record says and what counts against a send limit."""

from __future__ import annotations

import builtins
from collections.abc import Collection, Sequence
from datetime import datetime
from typing import Protocol

from ..models import Before, SendFilter, SendOutcome, SendRecord
from .table import Table


class SendLogRepository(Protocol):
    def add(self, record: SendRecord) -> None: ...

    def get(self, record_id: str) -> SendRecord | None: ...

    def settle(
        self,
        record_id: str,
        *,
        outcome: SendOutcome,
        error: str | None,
        refused: Sequence[str],
        message_id_header: str | None,
    ) -> bool:
        """Set how the send of the record ``record_id`` ended, every field
        given, so none is cleared by leaving it out. Whether there was
        such a record."""
        ...

    def settle_left(self, left: SendOutcome, outcome: SendOutcome, error: str) -> int:
        """Every record of a direct send, one with no outbox job, whose
        outcome is ``left``, set to ``outcome`` with ``error``. How many."""
        ...

    def sent_since(
        self,
        user_id: str,
        account_id: str,
        since: datetime,
        *,
        outcomes: Collection[SendOutcome],
    ) -> list[datetime]:
        """When the user's sends from the account with one of ``outcomes``
        happened after ``since``, oldest first."""
        ...

    def list(
        self,
        account_id: str,
        *,
        limit: int,
        before: Before | None,
        matching: SendFilter | None = None,
    ) -> list[SendRecord]:
        """Newest first, those older than ``before`` if given,
        and only those ``matching``."""
        ...

    def account_ids(self) -> builtins.list[str]:
        """Every account the audit has a send of, whether it exists or not."""
        ...

    def purge(self, before: datetime) -> int:
        """Remove the records older than ``before``. How many."""
        ...


class InMemorySendLogRepository:
    def __init__(self) -> None:
        self._records: Table[SendRecord] = Table("send")

    def add(self, record: SendRecord) -> None:
        self._records.add(record.id, record)

    def get(self, record_id: str) -> SendRecord | None:
        return self._records.get(record_id) if record_id in self._records else None

    def settle(
        self,
        record_id: str,
        *,
        outcome: SendOutcome,
        error: str | None,
        refused: Sequence[str],
        message_id_header: str | None,
    ) -> bool:
        if record_id not in self._records:
            return False
        record = self._records.get(record_id)
        self._records.put(
            record_id,
            record.model_copy(
                update={
                    "outcome": outcome,
                    "error": error,
                    "refused": list(refused),
                    "message_id_header": message_id_header,
                }
            ),
        )
        return True

    def settle_left(self, left: SendOutcome, outcome: SendOutcome, error: str) -> int:
        found = [
            r
            for r in self._records.list()
            if r.outcome == left and r.outbox_job_id is None
        ]
        for record in found:
            self._records.put(
                record.id,
                record.model_copy(update={"outcome": outcome, "error": error}),
            )
        return len(found)

    def sent_since(
        self,
        user_id: str,
        account_id: str,
        since: datetime,
        *,
        outcomes: Collection[SendOutcome],
    ) -> list[datetime]:
        return sorted(
            r.created_at
            for r in self._records.list()
            if r.user_id == user_id
            and r.account_id == account_id
            and r.outcome in outcomes
            and r.created_at > since
        )

    def list(
        self,
        account_id: str,
        *,
        limit: int,
        before: Before | None,
        matching: SendFilter | None = None,
    ) -> list[SendRecord]:
        found = sorted(
            (
                r
                for r in self._records.list()
                if r.account_id == account_id
                and (matching is None or matching.matches(r))
            ),
            key=lambda r: (r.created_at, r.id),
            reverse=True,
        )
        if before is not None:
            found = [r for r in found if Before(r.created_at, r.id) < before]
        return found[:limit]

    def account_ids(self) -> builtins.list[str]:
        return sorted({r.account_id for r in self._records.list()})

    def purge(self, before: datetime) -> int:
        return self._records.drop_where(lambda r: r.created_at < before)
