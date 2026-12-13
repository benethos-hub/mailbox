"""The clock in UTC, and the days of a zone: their day on both sides
of UTC, their midnights and their spans across a clock change."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

from benethos_mailbox_common.times import clock

BERLIN = ZoneInfo("Europe/Berlin")
NEW_YORK = ZoneInfo("America/New_York")
MINUTE = timedelta(minutes=1)


def test_now_is_in_utc() -> None:
    now = clock.utc_now()
    assert now.tzinfo is UTC
    assert now.utcoffset() == timedelta(0)


def test_the_day_turns_at_midnight_of_the_zone_east_of_utc() -> None:
    turn = datetime(2026, 12, 12, 23, 0, tzinfo=UTC)  # midnight in Berlin
    assert clock.day_in(turn - MINUTE, BERLIN) == date(2026, 12, 12)
    assert clock.day_in(turn, BERLIN) == date(2026, 12, 13)
    assert clock.day_in(turn, UTC) == date(2026, 12, 12)


def test_the_day_turns_at_midnight_of_the_zone_west_of_utc() -> None:
    turn = datetime(2026, 12, 13, 5, 0, tzinfo=UTC)  # midnight in New York
    assert clock.day_in(turn - MINUTE, NEW_YORK) == date(2026, 12, 12)
    assert clock.day_in(turn, NEW_YORK) == date(2026, 12, 13)
    assert clock.day_in(turn, UTC) == date(2026, 12, 13)


def test_a_time_without_a_zone_has_no_day() -> None:
    with pytest.raises(ValueError, match="zone"):
        clock.day_in(datetime(2026, 12, 13, 12, 0), BERLIN)


def test_midnight_on_the_days_of_a_clock_change() -> None:
    """The last Sunday of March has 23 hours in Berlin, the last of
    October 25."""
    spring = clock.midnight(date(2026, 3, 29), BERLIN)
    after_spring = clock.midnight(date(2026, 3, 30), BERLIN)
    assert spring == datetime(2026, 3, 28, 23, 0, tzinfo=UTC)
    assert after_spring == datetime(2026, 3, 29, 22, 0, tzinfo=UTC)
    assert after_spring - spring == timedelta(hours=23)
    autumn = clock.midnight(date(2026, 10, 25), BERLIN)
    after_autumn = clock.midnight(date(2026, 10, 26), BERLIN)
    assert autumn == datetime(2026, 10, 24, 22, 0, tzinfo=UTC)
    assert after_autumn == datetime(2026, 10, 25, 23, 0, tzinfo=UTC)
    assert after_autumn - autumn == timedelta(hours=25)


def test_midnight_answers_in_utc() -> None:
    found = clock.midnight(date(2026, 12, 13), timezone(timedelta(hours=5)))
    assert found.tzinfo is UTC
    assert found == datetime(2026, 12, 12, 19, 0, tzinfo=UTC)


def test_a_day_in_a_zone_starts_at_its_midnight() -> None:
    span = clock.day_span(date(2026, 11, 27), BERLIN)
    assert span.since == datetime(2026, 11, 26, 23, 0, tzinfo=UTC)
    assert span.until == datetime(2026, 11, 27, 23, 0, tzinfo=UTC)
    utc = clock.day_span(date(2026, 11, 27), UTC)
    assert (utc.since, utc.until) == (
        datetime(2026, 11, 27, tzinfo=UTC),
        datetime(2026, 11, 28, tzinfo=UTC),
    )


def test_a_day_of_a_clock_change_has_every_hour_once() -> None:
    spring = clock.day_span(date(2026, 3, 29), BERLIN)
    autumn = clock.day_span(date(2026, 10, 25), BERLIN)
    assert spring.until - spring.since == timedelta(hours=23)
    assert autumn.until - autumn.since == timedelta(hours=25)
    for first in (date(2026, 3, 28), date(2026, 3, 29), date(2026, 10, 25)):
        assert clock.day_span(first, BERLIN).until == (
            clock.day_span(first + timedelta(days=1), BERLIN).since
        )
