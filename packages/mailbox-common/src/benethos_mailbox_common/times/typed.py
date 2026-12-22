"""A time a person typed, read in their zone: a date and a time as a
browser's field sends it, and a day, each as the instant in UTC, and a
time written back into such a field. A time the zone skips at a clock
change is refused. One it passes twice is the first of the two. A time
UTC cannot write, past the last or before the first day of the
calendar, is no time."""

from __future__ import annotations

from datetime import UTC, date, datetime, time, tzinfo

from . import clock

# How a browser's field for a local date and time writes its value.
_FIELD = "%Y-%m-%dT%H:%M"


class NotATimeError(ValueError):
    """Text that names no time, or no day."""


class NoSuchTimeError(ValueError):
    """A time the zone skips at a clock change."""


def to_field(value: datetime, zone: tzinfo) -> str:
    """``value`` as a browser's field for a local date and time shows it,
    on the clocks of ``zone``: ``2026-12-13T14:30``, in UTC where the
    zone cannot write it. A time without a zone is refused, it names no
    instant."""
    if value.tzinfo is None:
        raise ValueError("a time needs its zone")
    try:
        return value.astimezone(zone).strftime(_FIELD)
    except OverflowError:
        return value.astimezone(UTC).strftime(_FIELD)


def typed_time(value: str, zone: tzinfo) -> datetime | None:
    """A date and a time such as ``2026-10-07T18:30``, in ``zone`` where
    it names none, in UTC. None for no value. Raises ``NotATimeError`` for
    text that names none, ``NoSuchTimeError`` for a time ``zone`` skips."""
    if not value:
        return None
    try:
        found = datetime.fromisoformat(value)
    except ValueError:
        raise NotATimeError(f"not a date and time: {value!r}") from None
    if found.tzinfo is None:
        return _in(found, zone)
    try:
        return found.astimezone(UTC)
    except OverflowError:
        raise NotATimeError(f"not a date and time: {value!r}") from None


def typed_day(value: str, zone: tzinfo) -> datetime | None:
    """The start of the day ``value`` names, such as ``2026-10-07``, in
    ``zone``, in UTC: its midnight, or where ``zone`` skips that at a clock
    change, the moment of the change. None for no value. Raises
    ``NotATimeError`` for text that names no day."""
    if not value:
        return None
    try:
        day = date.fromisoformat(value)
    except ValueError:
        raise NotATimeError(f"not a day: {value!r}") from None
    try:
        return _in(datetime.combine(day, time()), zone)
    except NoSuchTimeError:
        return clock.midnight(day, zone)


def _in(wall: datetime, zone: tzinfo) -> datetime:
    """``wall``, a time on the clocks of ``zone``, as the instant in UTC."""
    try:
        found = wall.replace(tzinfo=zone).astimezone(UTC)
    except OverflowError:
        raise NotATimeError(f"not a date and time: {wall:%Y-%m-%dT%H:%M}") from None
    if found.astimezone(zone).replace(tzinfo=None) != wall:
        raise NoSuchTimeError(f"{wall:%Y-%m-%d %H:%M} does not exist in this time zone")
    return found
