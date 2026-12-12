"""The time of day, for records and expiry. Services take a clock as a
parameter with this as the default, so tests can set the time."""

from __future__ import annotations

from benethos_mailbox_common.storage import clock

# As a database keeps a time, in UTC, so that times compare as text.
iso = clock.iso
parse_iso = clock.parse_iso
utc_now = clock.utc_now
