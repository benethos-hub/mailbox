"""The settings the database rules: one contract, the same tests in
memory, in SQLite and on PostgreSQL (docs/mailbox-service/concept/settings.md)."""

from __future__ import annotations

from datetime import UTC, datetime

from benethos_mailbox_service.data.storage import Repositories, StoredSetting

NOW = datetime(2026, 12, 20, 22, 0, tzinfo=UTC)
LOOPBACK = StoredSetting("connect_loopback", "true", "changed", NOW)
HOSTS = StoredSetting("connect_redirect_hosts", None, "default", NOW)


def test_a_new_store_takes_its_settings_from_the_database(
    repositories: Repositories,
) -> None:
    state = repositories.settings.state()
    assert (state.source, state.rows, state.counter) == ("database", {}, 0)
    assert repositories.settings.counter() == 0


def test_rows_are_written_in_place_and_raise_the_counter(
    repositories: Repositories,
) -> None:
    store = repositories.settings
    store.write([LOOPBACK, HOSTS])
    store.write([StoredSetting("connect_loopback", "false", "outside", NOW)])
    state = store.state()
    assert state.rows == {
        "connect_loopback": StoredSetting("connect_loopback", "false", "outside", NOW),
        "connect_redirect_hosts": HOSTS,
    }
    assert state.counter == store.counter() == 2


def test_the_source_changes_with_a_write_and_the_rows_stay(
    repositories: Repositories,
) -> None:
    store = repositories.settings
    store.write([LOOPBACK], source="configuration")
    assert store.state().source == "configuration"
    store.write([], source="database")
    state = store.state()
    assert (state.source, list(state.rows), state.counter) == (
        "database",
        ["connect_loopback"],
        2,
    )
