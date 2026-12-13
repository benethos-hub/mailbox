from __future__ import annotations

from datetime import UTC, timedelta

from benethos_mailbox_common.times import clock


def test_now_is_in_utc() -> None:
    now = clock.utc_now()
    assert now.tzinfo is UTC
    assert now.utcoffset() == timedelta(0)
