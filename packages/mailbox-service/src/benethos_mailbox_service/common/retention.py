"""How long records are kept, and when the old ones are due to go.

A service that keeps records calls ``due`` as new ones come in. The
first call is due at once, so a service that has just started purges
before it writes. Then at most once per ``every``. The service removes
what is older than ``cutoff`` and says ``done``, or hands ``purge`` its
store's removal and records what it answers.

The days are read when they are used, so a change applies at the next
purge. A purge reads them once, for its cutoff and for what it answers.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta

from .settable import Settable, value_now

# How often at most old records are purged while new ones come in.
PURGE_EVERY = timedelta(hours=1)


@dataclass(frozen=True)
class Purged:
    """What a purge removed: how many records, older than when."""

    count: int
    before: datetime


def _before(now: datetime, days: int) -> datetime:
    """``days`` before ``now``, the first date there is where they reach
    past it: then every record is kept."""
    try:
        return now - timedelta(days=days)
    except OverflowError:
        return datetime.min.replace(tzinfo=now.tzinfo)


class Retention:
    def __init__(self, days: Settable[int], every: timedelta = PURGE_EVERY) -> None:
        """``days`` is how long a record is kept, 0 for ever."""
        self._days = days
        self._every = every
        self._done_at: datetime | None = None

    @property
    def days(self) -> int:
        """How long a record is kept, 0 for ever."""
        return value_now(self._days)

    def due(self, now: datetime) -> bool:
        """Whether old records are to go now. Never when kept for ever."""
        if not self.days:
            return False
        return self._done_at is None or now - self._done_at >= self._every

    def cutoff(self, now: datetime) -> datetime:
        """Records older than this go."""
        return _before(now, self.days)

    def done(self, now: datetime) -> None:
        """The old records went at ``now``."""
        self._done_at = now

    def purge(self, now: datetime, remove: Callable[[datetime], int]) -> Purged | None:
        """Remove with ``remove`` what is older than the days to keep, and
        say it is done. None when records are kept for ever or none went."""
        days = self.days
        if not days:
            return None
        before = _before(now, days)
        count = remove(before)
        self.done(now)
        return Purged(count, before) if count else None
