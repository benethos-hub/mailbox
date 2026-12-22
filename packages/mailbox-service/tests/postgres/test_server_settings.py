"""Two who change the settings at once on a server: each write counts, a
write worked out before another one is refused, and a reader never sees
the half of a write."""

from __future__ import annotations

import threading
from datetime import UTC, datetime

import pytest

from benethos_mailbox_service.data.storage import StoredSetting
from benethos_mailbox_service.data.storage.sql.settings import SqlSettingsRepository
from benethos_mailbox_service.errors import ConflictError

from ..postgres_helpers import database, schema

NOW = datetime(2026, 12, 22, 12, 0, tzinfo=UTC)


def _row(name: str) -> StoredSetting:
    return StoredSetting(name, "1", "changed", NOW)


@pytest.mark.parametrize("at", [None, 0])
def test_a_second_writer_waits_for_the_first_and_counts_on(at: int | None) -> None:
    with schema() as name:
        first, second = database(name), database(name)
        ended: list[Exception | None] = []

        def write() -> None:
            try:
                SqlSettingsRepository(second).write([_row("audit_days")], at=at)
            except ConflictError as exc:
                ended.append(exc)
            else:
                ended.append(None)

        try:
            other = threading.Thread(target=write)
            with first.transaction():
                SqlSettingsRepository(first).write([_row("link_seconds")], at=at)
                other.start()
                # Held by the row of the counter until the first is done.
                other.join(0.5)
                assert other.is_alive()
            other.join(10)
            state = SqlSettingsRepository(first).state()
            if at is None:
                assert ended == [None]
                assert (sorted(state.rows), state.counter) == (
                    ["audit_days", "link_seconds"],
                    2,
                )
            else:
                assert isinstance(ended[0], ConflictError)
                assert (list(state.rows), state.counter) == (["link_seconds"], 1)
        finally:
            first.close()
            second.close()
