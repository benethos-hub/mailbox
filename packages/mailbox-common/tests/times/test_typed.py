"""A time a person typed, read in their zone: an ordinary one, on both
sides of a clock change, one the zone skips and one it passes twice, a
day, no value and text that names none."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from benethos_mailbox_common.times import typed

BERLIN = ZoneInfo("Europe/Berlin")


def test_a_time_in_winter_and_in_summer() -> None:
    winter = typed.typed_time("2026-01-15T14:30", BERLIN)
    summer = typed.typed_time("2026-07-15T14:30", BERLIN)
    assert winter == datetime(2026, 1, 15, 13, 30, tzinfo=UTC)
    assert summer == datetime(2026, 7, 15, 12, 30, tzinfo=UTC)


def test_a_time_with_its_own_zone_keeps_it() -> None:
    found = typed.typed_time("2026-01-15T14:30+05:00", BERLIN)
    assert found == datetime(2026, 1, 15, 9, 30, tzinfo=UTC)


def test_a_time_the_zone_skips_is_refused() -> None:
    """At 02:00 on the last Sunday of March the clocks of Berlin go on to
    03:00: 02:30 is no time there."""
    with pytest.raises(ValueError, match="does not exist"):
        typed.typed_time("2026-03-29T02:30", BERLIN)


def test_a_time_the_zone_passes_twice_is_the_first() -> None:
    """At 03:00 on the last Sunday of October the clocks go back to
    02:00: 02:30 comes twice, and the first is in summer time."""
    found = typed.typed_time("2026-10-25T02:30", BERLIN)
    assert found == datetime(2026, 10, 25, 0, 30, tzinfo=UTC)
    assert found.astimezone(BERLIN).utcoffset() == timedelta(hours=2)


def test_a_day_starts_at_its_midnight_in_the_zone() -> None:
    assert typed.typed_day("2026-10-07", BERLIN) == datetime(
        2026, 10, 6, 22, 0, tzinfo=UTC
    )
    assert typed.typed_day("2026-10-07", UTC) == datetime(2026, 10, 7, tzinfo=UTC)


@pytest.mark.parametrize("read", [typed.typed_time, typed.typed_day])
def test_no_value_is_none(read: object) -> None:
    assert callable(read)
    assert read("", BERLIN) is None


@pytest.mark.parametrize(
    ("read", "text"),
    [(typed.typed_time, "tomorrow"), (typed.typed_day, "2026-13-01")],
)
def test_text_that_names_no_time_is_refused(read: object, text: str) -> None:
    assert callable(read)
    with pytest.raises(ValueError):
        read(text, BERLIN)
