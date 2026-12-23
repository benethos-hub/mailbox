"""The move on PostgreSQL: a database in SQLite into a schema and back is
the same export, the counting keys count on, a schema with tables or a
running service refuses it, and a move that fails leaves a schema the
service does not open."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from benethos_mailbox_common.storage import database as stored_database
from benethos_mailbox_common.storage import server_place as stored_place
from benethos_mailbox_common.storage.move import Misfit, misfits
from benethos_mailbox_service.data.models import ChangeRecord
from benethos_mailbox_service.data.storage import (
    Database,
    MoveError,
    move_records,
    repositories_on,
)
from benethos_mailbox_service.errors import StorageError, StorageUnavailableError

from ..postgres_helpers import database, schema, server
from ..schema_helpers import exported, run


def test_a_move_there_and_back_is_the_same_export(
    source: Database, tmp_path: Path
) -> None:
    before = exported(source)
    source.close()
    with schema() as name:
        there = move_records(tmp_path / "source.db", server(name))
        on_server = database(name)
        try:
            assert exported(on_server) == before
        finally:
            on_server.close()
        back = move_records(server(name), tmp_path / "back.db")
    assert there == back
    returned = Database(tmp_path / "back.db")
    try:
        assert exported(returned) == before
    finally:
        returned.close()


def test_an_audit_with_a_nul_from_before_schema_35_moves(tmp_path: Path) -> None:
    """The check of the move stops at the NUL. The step to schema 35
    writes it as its escape, so a service brought up to date can move."""
    path = tmp_path / "source.db"
    older = Database(path, schema=34)
    run(
        older,
        "INSERT INTO activity (id, at, activity, outcome, user_name, record, detail)"
        " VALUES ('evt_1', '2026-12-01T00:00:00Z', 'accounts.connect_failed',"
        " 'failed', 'Anna', NULL, ?)",
        ("could not connect a\x00b (imap): not a valid email address",),
    )
    assert misfits(older) == [Misfit("activity", "detail", 1)]
    older.close()
    newer = Database(path)
    assert misfits(newer) == []
    newer.close()
    with schema() as name:
        move_records(path, server(name))
        moved = database(name)
        try:
            [record] = repositories_on(moved).audit.list(limit=2, before=None)
        finally:
            moved.close()
    assert record.detail == (
        r"could not connect a\x00b (imap): not a valid email address"
    )


def test_the_numbers_stay_and_the_next_change_counts_on(
    source: Database, tmp_path: Path
) -> None:
    held = [row[0] for row in source.rows("changes")]
    source.close()
    record = ChangeRecord(
        type="message.created",
        id="msg_1",
        account_id="acc_seed2",
        at=datetime(2026, 11, 26, tzinfo=UTC),
    )
    with schema() as name:
        move_records(tmp_path / "source.db", server(name))
        moved = database(name)
        try:
            repositories_on(moved).changes.append([record])
            numbers = [row[0] for row in moved.rows("changes")]
        finally:
            moved.close()
    assert numbers[:-1] == held
    assert numbers[-1] > max(held)


def test_a_schema_with_tables_is_refused_and_kept(
    source: Database, tmp_path: Path
) -> None:
    source.close()
    with schema() as name:
        database(name).close()
        with pytest.raises(MoveError, match="holds tables"):
            move_records(tmp_path / "source.db", server(name))
        kept = database(name)
        try:
            assert list(kept.rows("users")) == []
        finally:
            kept.close()


def test_a_service_on_the_schema_refuses_the_move(
    source: Database, tmp_path: Path
) -> None:
    source.close()
    with schema() as name:
        move_records(tmp_path / "source.db", server(name))
        running = database(name)
        try:
            with running.serving():
                with pytest.raises(MoveError, match="the service is running"):
                    move_records(server(name), tmp_path / "back.db")
        finally:
            running.close()
    assert not (tmp_path / "back.db").exists()


def test_a_move_that_fails_halfway_leaves_a_schema_the_service_refuses(
    source: Database, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source.close()
    fill = stored_database.Database.fill

    def failing(self: stored_database.Database, table: str, *args: Any) -> int:
        if table == "users":
            raise StorageError("the server went away")
        return fill(self, table, *args)

    with schema() as name:
        monkeypatch.setattr(stored_database.Database, "fill", failing)
        with pytest.raises(StorageError, match="the server went away"):
            move_records(tmp_path / "source.db", server(name))
        monkeypatch.undo()
        with pytest.raises(StorageError, match="a move or restore into this database"):
            database(name)


def _away(place: stored_place.ServerPlace) -> None:
    """A server that is gone while the lock is asked for."""
    raise StorageUnavailableError(1, "AdminShutdown (57P01)")


def test_a_server_away_at_the_lock_is_no_running_service(
    source: Database, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source.close()
    with schema() as name:
        monkeypatch.setattr(stored_place.ServerPlace, "claimed", _away)
        with pytest.raises(StorageUnavailableError):
            move_records(tmp_path / "source.db", server(name))
