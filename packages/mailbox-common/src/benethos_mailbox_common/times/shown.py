"""The forms a time is shown in, in a zone: to the minute with the
zone's short name, the day, the time of day, short in a list and how
long ago. A time without a zone is refused, it names no instant. A
time the zone cannot write, past the last or before the first day of
the calendar on its clocks, is shown in UTC with that name. The forms
that depend on now take it, they never read the clock."""

from __future__ import annotations

from datetime import UTC, datetime, tzinfo


def to_minute(value: datetime, zone: tzinfo) -> str:
    """``2026-12-12 14:30 CET``."""
    return _in(value, zone).strftime("%Y-%m-%d %H:%M %Z")


def to_day(value: datetime, zone: tzinfo) -> str:
    """``2026-12-12``, the day in ``zone``."""
    return _in(value, zone).strftime("%Y-%m-%d")


def to_clock(value: datetime, zone: tzinfo) -> str:
    """``14:30 CET``, the time of day with the zone's short name."""
    return _in(value, zone).strftime("%H:%M %Z")


def to_short(value: datetime, zone: tzinfo, now: datetime) -> str:
    """A time in a list, in ``zone``: on the day of ``now`` the time of
    day alone (``14:30``), in its year the day and the month (``13 Dec``),
    older the day with its year (``13 Dec 2025``)."""
    at, today = _in(value, zone), _in(now, zone)
    if at.date() == today.date():
        return at.strftime("%H:%M")
    month = _MONTHS[at.month - 1]
    if at.year == today.year:
        return f"{at.day} {month}"
    return f"{at.day} {month} {at.year}"


# In English whatever the locale of the machine.
_MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()


def to_ago(value: datetime, zone: tzinfo, now: datetime) -> str:
    """How long before ``now``: under a day ``just now``, ``3 minutes
    ago``, ``2 hours ago``. A day and more ago, and a time to come, is
    ``to_minute`` in ``zone``. It counts real time, also across a clock
    change."""
    if now.tzinfo is None or value.tzinfo is None:
        raise ValueError("a time needs its zone")
    seconds = (now - value).total_seconds()
    if not 0 <= seconds < _DAY:
        return to_minute(value, zone)
    if seconds < _MINUTE:
        return "just now"
    if seconds < _HOUR:
        return f"{_with_unit(int(seconds // _MINUTE), 'minute')} ago"
    return f"{_with_unit(int(seconds // _HOUR), 'hour')} ago"


_MINUTE, _HOUR, _DAY = 60, 3600, 86400


def _with_unit(count: int, word: str) -> str:
    """``1 minute``, ``2 minutes``: the group imports no other."""
    return f"{count} {word}" if count == 1 else f"{count} {word}s"


def _in(value: datetime, zone: tzinfo) -> datetime:
    if value.tzinfo is None:
        raise ValueError("a time needs its zone")
    try:
        return value.astimezone(zone)
    except OverflowError:
        return value.astimezone(UTC)
