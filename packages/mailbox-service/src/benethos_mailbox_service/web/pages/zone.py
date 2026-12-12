"""The time zone of a request to the UI: the one the user chose, else
the one their browser names in a cookie, else UTC.

The page's own script (``static/js/early.js``) writes the browser's zone
into the cookie. A name the zone data does not know, or one too long to
be a name, counts as none. The server alone formats and reads a time.
"""

from __future__ import annotations

from zoneinfo import ZoneInfo

from fastapi import Request

from benethos_mailbox_common.times import zones

from ..services import get_zones
from .session import found_for

COOKIE = "mailbox_ui_zone"
# The longest name of the zone data has 32 characters.
MAX_NAME = 64
# Where ``zone_of`` keeps what it found, for the rest of the request.
_FOUND = "ui_zone"


def zone_of(request: Request) -> ZoneInfo:
    """The zone the request's times are shown and read in."""
    found: ZoneInfo | None = getattr(request.state, _FOUND, None)
    if found is None:
        found = chosen_zone(request) or browser_zone(request) or zones.zone_named("")
        setattr(request.state, _FOUND, found)
    return found


def chosen_zone(request: Request) -> ZoneInfo | None:
    """The zone the signed-in user chose, None for none."""
    current = found_for(request)
    if current is None:
        return None
    return _named(get_zones(request).zone_of(current.access))


def browser_zone(request: Request) -> ZoneInfo | None:
    """The zone the browser named in its cookie, None for none."""
    return _named(request.cookies.get(COOKIE))


def _named(name: str | None) -> ZoneInfo | None:
    if not name or len(name) > MAX_NAME:
        return None
    try:
        return zones.zone_named(name)
    except ValueError:
        return None
