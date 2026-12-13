"""The time of day, for records and expiry. Services take a clock as a
parameter with this as the default, so tests can set the time."""

from __future__ import annotations

from benethos_mailbox_common.times import clock, stamps

# As a database keeps a time, in UTC, so that times compare as text.
iso = stamps.to_iso
parse_iso = stamps.from_iso
utc_now = clock.utc_now
