"""The forms a time is shown in, in a zone: to the minute with the
zone's short name, the day and the time of day. A time without a zone
is refused, it names no instant."""

from __future__ import annotations

from datetime import datetime, tzinfo


def to_minute(value: datetime, zone: tzinfo) -> str:
    """``2026-12-12 14:30 CET``."""
    return _in(value, zone).strftime("%Y-%m-%d %H:%M %Z")


def to_day(value: datetime, zone: tzinfo) -> str:
    """``2026-12-12``, the day in ``zone``."""
    return _in(value, zone).strftime("%Y-%m-%d")


def to_clock(value: datetime, zone: tzinfo) -> str:
    """``14:30 CET``, the time of day with the zone's short name."""
    return _in(value, zone).strftime("%H:%M %Z")


def _in(value: datetime, zone: tzinfo) -> datetime:
    if value.tzinfo is None:
        raise ValueError("a time needs its zone")
    return value.astimezone(zone)
