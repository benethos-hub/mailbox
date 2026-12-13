"""The forms of a time in a zone, on both sides of a clock change, in
UTC, short in a list and how long ago at each bound, and a time without
a zone refused."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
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


@pytest.mark.parametrize("form", [shown.to_minute, shown.to_day, shown.to_clock])
def test_a_time_without_a_zone_is_refused(form: object) -> None:
    assert callable(form)
    with pytest.raises(ValueError, match="zone"):
        form(datetime(2026, 1, 15, 13, 30), UTC)


NOW = datetime(2026, 12, 13, 13, 30, tzinfo=UTC)  # 14:30 in Berlin


def test_a_short_time_today_is_its_time_of_day() -> None:
    assert shown.to_short(NOW - timedelta(hours=3), BERLIN, NOW) == "11:30"


def test_a_short_time_this_year_is_its_day_and_month() -> None:
    assert shown.to_short(datetime(2026, 2, 3, 9, 0, tzinfo=UTC), BERLIN, NOW) == (
        "3 Feb"
    )


def test_a_short_time_of_an_older_year_has_its_year() -> None:
    older = datetime(2025, 12, 13, 9, 0, tzinfo=UTC)
    assert shown.to_short(older, BERLIN, NOW) == "13 Dec 2025"


def test_a_short_time_turns_its_day_in_the_zone() -> None:
    """23:30 UTC on the 12th is half past midnight on the 13th in Berlin:
    today there, yesterday in UTC."""
    late = datetime(2026, 12, 12, 23, 30, tzinfo=UTC)
    assert shown.to_short(late, BERLIN, NOW) == "00:30"
    assert shown.to_short(late, UTC, NOW) == "12 Dec"


@pytest.mark.parametrize(
    ("seconds", "said"),
    [
        (0, "just now"),
        (59, "just now"),
        (60, "1 minute ago"),
        (180, "3 minutes ago"),
        (3599, "59 minutes ago"),
        (3600, "1 hour ago"),
        (7200, "2 hours ago"),
        (86399, "23 hours ago"),
        (86400, "2026-12-12 14:30 CET"),
        (-1, "2026-12-13 14:30 CET"),
    ],
)
def test_ago_at_its_bounds(seconds: int, said: str) -> None:
    value = NOW - timedelta(seconds=seconds)
    assert shown.to_ago(value, BERLIN, NOW) == said


@pytest.mark.parametrize(
    ("value", "now", "said"),
    [
        # Autumn: the clocks go back, two real hours pass between the two.
        (
            datetime(2026, 10, 25, 0, 30, tzinfo=UTC),
            datetime(2026, 10, 25, 2, 30, tzinfo=UTC),
            "2 hours ago",
        ),
        # Spring: the clocks go forward, 45 real minutes pass.
        (
            datetime(2026, 3, 29, 0, 30, tzinfo=UTC),
            datetime(2026, 3, 29, 1, 15, tzinfo=UTC),
            "45 minutes ago",
        ),
    ],
)
def test_ago_counts_real_time_across_a_clock_change(
    value: datetime, now: datetime, said: str
) -> None:
    assert shown.to_ago(value, BERLIN, now) == said


def test_ago_refuses_a_time_without_a_zone() -> None:
    with pytest.raises(ValueError, match="zone"):
        shown.to_ago(datetime(2026, 12, 13, 13, 0), BERLIN, NOW)
    with pytest.raises(ValueError, match="zone"):
        shown.to_ago(NOW, BERLIN, datetime(2026, 12, 13, 14, 0))


def test_a_time_the_zone_cannot_write_is_shown_in_utc() -> None:
    late = datetime(9999, 12, 31, 23, 30, tzinfo=UTC)
    early = datetime(1, 1, 1, 0, 30, tzinfo=UTC)
    assert shown.to_minute(late, BERLIN) == "9999-12-31 23:30 UTC"
    assert shown.to_day(late, BERLIN) == "9999-12-31"
    assert shown.to_clock(early, ZoneInfo("America/New_York")) == "00:30 UTC"
