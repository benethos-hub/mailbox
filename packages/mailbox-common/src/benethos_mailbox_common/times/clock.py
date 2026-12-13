"""What time it is, and the days of a zone. The one place that reads
the clock: every other function of the group takes the time it works
on. A day of a zone runs from its midnight up to the next, so a day of
a clock change has 23 or 25 hours. Each answer is in UTC."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta, tzinfo

_ONE_DAY = timedelta(days=1)


@dataclass(frozen=True, slots=True)
class DaySpan:
    """A day of a zone: ``since`` its midnight, ``until`` the next, both
    in UTC. ``until`` belongs to the next day."""

    since: datetime
    until: datetime


def utc_now() -> datetime:
    """Now, in UTC."""
    return datetime.now(UTC)


def day_in(value: datetime, zone: tzinfo) -> date:
    """The day ``value`` falls on in ``zone``. A time without a zone is
    refused, it names no instant."""
    if value.tzinfo is None:
        raise ValueError("a time needs its zone")
    return value.astimezone(zone).date()


def midnight(day: date, zone: tzinfo) -> datetime:
    """Midnight at the start of ``day`` in ``zone``, in UTC."""
    return datetime.combine(day, time(), tzinfo=zone).astimezone(UTC)


def day_span(day: date, zone: tzinfo) -> DaySpan:
    """``day`` in ``zone``, from its midnight up to the next."""
    return DaySpan(midnight(day, zone), midnight(day + _ONE_DAY, zone))
