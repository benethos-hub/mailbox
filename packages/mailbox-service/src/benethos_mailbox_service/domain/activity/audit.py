"""The audit of administration (docs/mailbox-service/AUDIT.md): the activities marked
``audited``, kept in the database for the days the settings say.

The log is for the operator and may be dropped. The audit answers who
changed what, when, for as long as the deployment keeps it. A record is
the activity's line in fields: who, how they came, from where, what
they touched, and the outcome. ``audit`` in ``service`` reads it.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime

from benethos_mailbox_common.log import redact
from benethos_mailbox_common.values import secret, text

from ...common import shown_text
from ...common.clock import utc_now
from ...common.retention import Purged, Retention
from ...common.settable import Settable
from ...data.models import ActivityFilter, ActivityRecord, Page
from ...data.storage import AuditRepository
from .. import paging
from ..rights import Access
from .base import Activity

# Days a record is kept, unless the settings say otherwise. 0 keeps
# every record.
KEEP_DAYS = 90
CURSOR = "a_"
# What one record holds of a text at most. An id of the service is far
# shorter: a longer one was typed by a caller.
LONGEST_RECORD = 200
LONGEST_DETAIL = 8000


class Audit:
    def __init__(
        self,
        store: AuditRepository,
        clock: Callable[[], datetime] = utc_now,
        days: Settable[int] = KEEP_DAYS,
    ) -> None:
        """``days`` is how long a record is kept, 0 for ever."""
        self._store = store
        self._clock = clock
        self._retention = Retention(days)

    def keep_for(self, days: Settable[int]) -> None:
        """``days`` from now on: the audit is made before the settings
        that change while the service runs, which name them then."""
        self._retention = Retention(days)

    @property
    def days(self) -> int:
        """How long a record is kept, 0 for ever."""
        return self._retention.days

    def keep(self, activity: Activity) -> Purged | None:
        """Store the activity. Old records go first when a purge is due:
        what it removed, if anything."""
        purged = self.purge() if self._retention.due(self._clock()) else None
        by = activity.by
        self._store.add(
            ActivityRecord(
                id=secret.new_id("evt"),
                at=activity.at or self._clock(),
                activity=activity.kind(),
                user_id=by.user_id,
                user_name=text.escaped(by.name),
                credential=by.credential,
                record=_written(activity.touched(), LONGEST_RECORD),
                source=by.source,
                outcome=activity.outcome,
                # No line names a secret on purpose. One a library put
                # into an error is masked here as in the log.
                detail=_written(redact.redact(activity.detail()), LONGEST_DETAIL),
            )
        )
        return purged

    def purge(self) -> Purged | None:
        """Remove the records older than the days to keep."""
        return self._retention.purge(self._clock(), self._store.purge)

    def list_activity(
        self,
        access: Access,
        *,
        limit: int,
        cursor: str | None = None,
        matching: ActivityFilter | None = None,
    ) -> Page[ActivityRecord]:
        """The audit, newest first."""
        access.require("list_activity")
        before = paging.decode_before(CURSOR, cursor)
        found = self._store.list(limit=limit + 1, before=before, matching=matching)
        return paging.page_before(found, limit, CURSOR, lambda record: record.at)


def _written(value: str | None, most: int) -> str | None:
    """``value`` as a record holds it: a control character as its escape,
    as in the line of the log, since PostgreSQL takes no NUL in a text
    and what a caller typed may hold one, and no longer than ``most``."""
    return None if value is None else shown_text.cut(text.escaped(value), most)


def audited() -> list[str]:
    """The names of every activity the audit keeps, sorted."""
    found: set[str] = set()
    todo: list[type[Activity]] = [Activity]
    while todo:
        for cls in todo.pop().__subclasses__():
            todo.append(cls)
            if cls.audited and cls.name:
                found.add(cls.kind())
    return sorted(found)
