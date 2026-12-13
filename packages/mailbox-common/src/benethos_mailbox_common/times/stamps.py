"""How a program writes a time: as text in UTC, so that times compare as
text, in a column, a cursor or a stored state, and in the name of a
file, and as a line of the log writes it. A time without a zone is
refused, it names no instant."""

from __future__ import annotations

from datetime import UTC, datetime, tzinfo
from typing import overload


@overload
def to_iso(value: datetime) -> str: ...
@overload
def to_iso(value: None) -> None: ...
@overload
def to_iso(value: datetime | None) -> str | None: ...
def to_iso(value: datetime | None) -> str | None:
    """A time as text, in UTC, so that times compare as text: in a
    column of the database, a cursor or a stored state. A time without a
    zone is refused."""
    if value is None:
        return None
    if value.tzinfo is None:
        raise ValueError("a time without a zone cannot be stored")
    return value.astimezone(UTC).isoformat()


@overload
def from_iso(value: str) -> datetime: ...
@overload
def from_iso(value: None) -> None: ...
@overload
def from_iso(value: str | None) -> datetime | None: ...
def from_iso(value: str | None) -> datetime | None:
    """The time ``to_iso`` wrote, None for none."""
    return datetime.fromisoformat(value) if value else None


def to_file_name(value: datetime) -> str:
    """A time in the name of a file, in UTC to the second:
    ``20261213T133000Z``. Names written so sort as their times."""
    if value.tzinfo is None:
        raise ValueError("a time without a zone cannot name a file")
    return value.astimezone(UTC).strftime("%Y%m%dT%H%M%SZ")


def to_log(value: datetime, zone: tzinfo | None = None) -> str:
    """A time as every line of the log writes it, wherever it stands:
    ISO 8601 to the millisecond with the offset, in ``zone``, the local
    time of this machine for None. ``2026-09-28T10:12:22.123+02:00``."""
    if value.tzinfo is None:
        raise ValueError("a time without a zone cannot be logged")
    return value.astimezone(zone).isoformat(timespec="milliseconds")
