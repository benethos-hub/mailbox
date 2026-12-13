"""What time it is. The one place that reads the clock: every other
function of the group takes the time it works on."""

from __future__ import annotations

from datetime import UTC, datetime


def utc_now() -> datetime:
    """Now, in UTC."""
    return datetime.now(UTC)
