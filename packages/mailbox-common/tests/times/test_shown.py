"""The forms of a time in a zone, on both sides of a clock change, in
UTC, and a time without a zone refused."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from benethos_mailbox_common.times import shown

BERLIN = ZoneInfo("Europe/Berlin")
WINTER = datetime(2026, 1, 15, 13, 30, tzinfo=UTC)
SUMMER = datetime(2026, 7, 15, 12, 30, tzinfo=UTC)


def test_winter_and_summer_have_their_names_and_offsets() -> None:
    assert shown.to_minute(WINTER, BERLIN) == "2026-01-15 14:30 CET"
    assert shown.to_minute(SUMMER, BERLIN) == "2026-07-15 14:30 CEST"
    assert shown.to_clock(WINTER, BERLIN) == "14:30 CET"
    assert shown.to_clock(SUMMER, BERLIN) == "14:30 CEST"


def test_the_day_is_the_day_in_the_zone() -> None:
    late = datetime(2026, 12, 12, 23, 30, tzinfo=UTC)
    assert shown.to_day(late, UTC) == "2026-12-12"
    assert shown.to_day(late, BERLIN) == "2026-12-13"


def test_in_utc() -> None:
    assert shown.to_minute(WINTER, UTC) == "2026-01-15 13:30 UTC"


def test_midnight_on_the_day_of_a_clock_change() -> None:
    """The last Sunday of March has 23 hours in Berlin."""
    start = shown.midnight(date(2026, 3, 29), BERLIN)
    end = shown.midnight(date(2026, 3, 30), BERLIN)
    assert start.utcoffset() == timedelta(hours=1)
    assert end.utcoffset() == timedelta(hours=2)
    assert end.astimezone(UTC) - start.astimezone(UTC) == timedelta(hours=23)


@pytest.mark.parametrize("form", [shown.to_minute, shown.to_day, shown.to_clock])
def test_a_time_without_a_zone_is_refused(form: object) -> None:
    assert callable(form)
    with pytest.raises(ValueError, match="zone"):
        form(datetime(2026, 1, 15, 13, 30), UTC)
