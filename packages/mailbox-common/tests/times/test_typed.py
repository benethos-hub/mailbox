"""A time a person typed, read in their zone: an ordinary one, on both
sides of a clock change, one the zone skips and one it passes twice, a
day, no value and text that names none, each refusal by its class, and
a time written back into the field."""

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
    with pytest.raises(typed.NoSuchTimeError) as refused:
        typed.typed_time("2026-03-29T02:30", BERLIN)
    assert str(refused.value) == "2026-03-29 02:30 does not exist in this time zone"
    assert isinstance(refused.value, ValueError)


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


@pytest.mark.parametrize(
    ("day", "zone", "start"),
    [
        ("2026-09-06", "America/Santiago", datetime(2026, 9, 6, 4, tzinfo=UTC)),
        ("2026-03-29", "Asia/Beirut", datetime(2026, 3, 28, 22, tzinfo=UTC)),
    ],
)
def test_a_day_whose_midnight_is_skipped_starts_at_the_change(
    day: str, zone: str, start: datetime
) -> None:
    assert typed.typed_day(day, ZoneInfo(zone)) == start
    with pytest.raises(typed.NoSuchTimeError):
        typed.typed_time(f"{day}T00:00", ZoneInfo(zone))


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
    with pytest.raises(typed.NotATimeError) as refused:
        read(text, BERLIN)
    assert isinstance(refused.value, ValueError)


@pytest.mark.parametrize(
    ("value", "zone", "field"),
    [
        (datetime(2026, 1, 15, 13, 30, 45, tzinfo=UTC), BERLIN, "2026-01-15T14:30"),
        (datetime(2026, 7, 15, 12, 30, 45, tzinfo=UTC), BERLIN, "2026-07-15T14:30"),
        (datetime(2026, 7, 15, 12, 30, 45, tzinfo=UTC), UTC, "2026-07-15T12:30"),
    ],
)
def test_a_time_written_into_the_field_reads_back(
    value: datetime, zone: ZoneInfo, field: str
) -> None:
    assert typed.to_field(value, zone) == field
    assert typed.typed_time(typed.to_field(value, zone), zone) == value.replace(
        second=0
    )


def test_a_time_without_a_zone_goes_into_no_field() -> None:
    with pytest.raises(ValueError, match="zone"):
        typed.to_field(datetime(2026, 1, 15, 14, 30), BERLIN)


@pytest.mark.parametrize(
    ("text", "zone"),
    [
        ("9999-12-31T23:59", ZoneInfo("America/New_York")),
        ("0001-01-01T00:30", ZoneInfo("Asia/Tokyo")),
        ("9999-12-31T23:59-05:00", UTC),
    ],
)
def test_a_time_utc_cannot_write_is_not_a_time(text: str, zone: ZoneInfo) -> None:
    with pytest.raises(typed.NotATimeError):
        typed.typed_time(text, zone)


def test_a_day_utc_cannot_write_is_not_a_day() -> None:
    with pytest.raises(typed.NotATimeError):
        typed.typed_day("0001-01-01", ZoneInfo("Europe/Berlin"))


def test_a_field_the_zone_cannot_write_is_in_utc() -> None:
    late = datetime(9999, 12, 31, 23, 30, tzinfo=UTC)
    assert typed.to_field(late, ZoneInfo("Europe/Berlin")) == "9999-12-31T23:30"
