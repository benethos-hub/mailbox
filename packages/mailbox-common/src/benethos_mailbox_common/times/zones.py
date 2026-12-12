"""A time zone by its name in the IANA database, such as Europe/Berlin.

The zone data comes from the system, or with the extra ``times``
(tzdata) where the system has none, as on Windows or in a slim image.
Without either, a name cannot be read, and the error says which extra
is missing."""

from __future__ import annotations

from zoneinfo import ZoneInfo, ZoneInfoNotFoundError, available_timezones

UNKNOWN = "a time zone is a name of the IANA database, such as Europe/Berlin"
NO_DATA = "the zone data is missing: pip install 'benethos-mailbox-common[times]'"


def zone_named(name: str) -> ZoneInfo:
    """The zone of ``name``, UTC for an empty one. A name the zone data
    does not know, or one the system cannot open as a file, raises
    ``ValueError``, and so does a system without zone data, saying so."""
    try:
        return ZoneInfo(name or "UTC")
    except (ZoneInfoNotFoundError, ValueError, OSError):
        if not available_timezones():
            raise ValueError(NO_DATA) from None
        raise ValueError(UNKNOWN) from None


def zone_names() -> list[str]:
    """Every name the zone data knows, sorted, for a person to choose
    from. Empty without zone data."""
    return sorted(available_timezones())
