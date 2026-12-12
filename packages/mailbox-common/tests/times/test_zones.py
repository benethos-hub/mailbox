"""A time zone by its name: a known one, UTC for none, an unknown one
refused with the sentence a person reads, and a system without zone
data named as such."""

from __future__ import annotations

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from benethos_mailbox_common.times import zones


def test_a_known_name() -> None:
    berlin = zones.zone_named("Europe/Berlin")
    assert berlin.key == "Europe/Berlin"
    assert datetime(2026, 7, 1, tzinfo=berlin).utcoffset() == timedelta(hours=2)


@pytest.mark.parametrize("name", ["", "UTC"])
def test_none_and_utc_are_utc(name: str) -> None:
    assert zones.zone_named(name) == ZoneInfo("UTC")


@pytest.mark.parametrize(
    "name", ["Europe/Nowhere", "../etc/passwd", "Berlin", "Europe/Berlin\n"]
)
def test_an_unknown_name_is_refused(name: str) -> None:
    with pytest.raises(ValueError) as refused:
        zones.zone_named(name)
    assert str(refused.value) == (
        "a time zone is a name of the IANA database, such as Europe/Berlin"
    )


def test_without_zone_data_the_extra_is_named(monkeypatch: pytest.MonkeyPatch) -> None:
    def nothing(name: str) -> ZoneInfo:
        raise zones.ZoneInfoNotFoundError(name)

    monkeypatch.setattr(zones, "ZoneInfo", nothing)
    monkeypatch.setattr(zones, "available_timezones", set)
    with pytest.raises(ValueError, match=r"benethos-mailbox-common\[times\]"):
        zones.zone_named("Europe/Berlin")


def test_the_names_to_choose_from_are_sorted() -> None:
    names = zones.zone_names()
    assert names == sorted(names)
    assert {"Europe/Berlin", "America/St_Johns", "UTC"} <= set(names)
    for name in names[:: max(1, len(names) // 20)]:
        zones.zone_named(name)
