"""The settings the database rules: one contract, the same tests in
memory, in SQLite and on PostgreSQL (docs/mailbox-service/concept/settings.md)."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from benethos_mailbox_service.data.storage import (
    Repositories,
    Sealed,
    StoredSetting,
    WrappedKey,
)
from benethos_mailbox_service.errors import ConflictError

NOW = datetime(2026, 12, 20, 22, 0, tzinfo=UTC)
LOOPBACK = StoredSetting("connect_loopback", "true", "changed", NOW)
HOSTS = StoredSetting("connect_redirect_hosts", None, "default", NOW)
SECRET = "oauth_google_client_secret"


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


def test_a_secret_is_kept_sealed_beside_its_row(repositories: Repositories) -> None:
    repositories.keys.add(WrappedKey("key_a", b"n", b"c"))
    store = repositories.settings
    sealed = Sealed("key_a", b"nonce", b"ciphertext")
    secret = StoredSetting(SECRET, None, "changed", NOW, sealed)
    store.write([secret, LOOPBACK])
    rows = store.state().rows
    assert rows[SECRET] == secret
    assert rows["connect_loopback"].sealed is None
    # Written without one, the sealed value is gone.
    store.write([StoredSetting(SECRET, None, "default", NOW)])
    assert store.state().rows[SECRET].sealed is None


def test_a_write_worked_out_at_an_older_counter_is_refused(
    repositories: Repositories,
) -> None:
    store = repositories.settings
    # A new store has no counter yet: it counts from none.
    store.write([LOOPBACK], at=0)
    with pytest.raises(ConflictError, match="changed meanwhile"):
        store.write([HOSTS], at=0)
    state = store.state()
    assert (list(state.rows), state.counter) == (["connect_loopback"], 1)
    store.write([HOSTS], at=1)
    assert store.counter() == 2
