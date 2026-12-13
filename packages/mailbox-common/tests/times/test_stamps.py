from __future__ import annotations

from datetime import UTC, datetime, timedelta, timezone

import pytest

from benethos_mailbox_common.times import stamps

WINTER = datetime(2026, 12, 13, 14, 30, tzinfo=timezone(timedelta(hours=1)))


def test_a_time_is_stored_as_text_in_utc() -> None:
    assert stamps.to_iso(WINTER) == "2026-12-13T13:30:00+00:00"


def test_stored_times_compare_as_the_times_do() -> None:
    earlier = datetime(2026, 12, 13, 13, 0, tzinfo=UTC)
    assert stamps.to_iso(earlier) < stamps.to_iso(WINTER)


def test_a_time_without_a_zone_is_not_stored() -> None:
    with pytest.raises(ValueError, match="a time without a zone cannot be stored"):
        stamps.to_iso(datetime(2026, 12, 13, 14, 30))


def test_none_passes_both_ways() -> None:
    assert stamps.to_iso(None) is None
    assert stamps.from_iso(None) is None
    assert stamps.from_iso("") is None


def test_a_stored_time_reads_back() -> None:
    stored = stamps.to_iso(WINTER)
    assert stamps.from_iso(stored) == WINTER
    assert stamps.from_iso(stored).tzinfo == UTC


def test_a_time_in_a_file_name_is_written_in_utc() -> None:
    assert stamps.to_file_name(WINTER) == "20261213T133000Z"
    assert stamps.to_file_name(datetime(2026, 12, 13, 13, 30, tzinfo=UTC)) == (
        "20261213T133000Z"
    )


def test_a_time_without_a_zone_names_no_file() -> None:
    with pytest.raises(ValueError, match="zone"):
        stamps.to_file_name(datetime(2026, 12, 13, 13, 30))
