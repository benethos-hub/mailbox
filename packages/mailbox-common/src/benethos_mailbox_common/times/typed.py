"""A time a person typed, read in their zone: a date and a time as a
browser's field sends it, and a day, each as the instant in UTC. A time
the zone skips at a clock change is refused. One it passes twice is the
first of the two."""

from __future__ import annotations

from datetime import UTC, date, datetime, time, tzinfo


def typed_time(value: str, zone: tzinfo) -> datetime | None:
    """A date and a time such as ``2026-10-07T18:30``, in ``zone`` where
    it names none, in UTC. None for no value. Raises ``ValueError`` for text that
    names none, and for a time ``zone`` skips."""
    if not value:
        return None
    found = datetime.fromisoformat(value)
    return found.astimezone(UTC) if found.tzinfo is not None else _in(found, zone)


def typed_day(value: str, zone: tzinfo) -> datetime | None:
    """The start of the day ``value`` names, such as ``2026-10-07``, in
    ``zone``, in UTC. None for no value. Raises ``ValueError`` for text that
    names no day."""
    if not value:
        return None
    return _in(datetime.combine(date.fromisoformat(value), time()), zone)


def _in(wall: datetime, zone: tzinfo) -> datetime:
    """``wall``, a time on the clocks of ``zone``, as the instant in UTC."""
    found = wall.replace(tzinfo=zone).astimezone(UTC)
    if found.astimezone(zone).replace(tzinfo=None) != wall:
        raise ValueError(f"{wall:%Y-%m-%d %H:%M} does not exist in this time zone")
    return found
