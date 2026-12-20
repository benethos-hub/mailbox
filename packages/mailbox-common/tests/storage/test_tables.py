"""The schema a database says it is in: a number in ``meta``, and a value
that is none is a failure of the storage, never a bare ValueError."""

from __future__ import annotations

import sqlite3
from contextlib import closing
from dataclasses import replace
from pathlib import Path

import pytest
import sqlalchemy as sa

from benethos_mailbox_common.storage import sqlite_file, tables
from benethos_mailbox_common.storage.errors import OWN, StorageError

from .shape_helpers import SHAPE

# Tables whose keys were made three ways: a plain integer key, the same
# with AUTOINCREMENT on SQLite, and the key of a table of one row.
COUNTERS = sa.MetaData()
for _name, _options in (("plain", {}), ("counted", {"sqlite_autoincrement": True})):
    sa.Table(
        _name,
        COUNTERS,
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("value", sa.Text),
        **_options,
    )
sa.Table(
    "one",
    COUNTERS,
    sa.Column("id", sa.Integer, primary_key=True, autoincrement=False),
    sa.Column("value", sa.Text),
)
COUNTED_SHAPE = replace(SHAPE, metadata=COUNTERS)


def _file(path: Path, value: str) -> Path:
    with closing(sqlite3.connect(path)) as raw, raw:
        raw.execute("CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
        raw.execute("INSERT INTO meta VALUES ('schema_version', ?)", (value,))
    return path


@pytest.mark.parametrize(("value", "schema"), [("3", 3), ("12", 12)])
def test_the_schema_is_the_number_in_meta(
    tmp_path: Path, value: str, schema: int
) -> None:
    path = _file(tmp_path / "state.db", value)
    engine = sa.create_engine(f"sqlite:///{path}")
    try:
        with engine.connect() as conn:
            assert tables.stored_schema(conn, SHAPE) == schema
    finally:
        engine.dispose()
    with closing(sqlite3.connect(path)) as raw:
        assert sqlite_file.schema_version(raw, OWN) == schema


def test_a_schema_that_is_no_number_is_a_failure_of_the_storage(
    tmp_path: Path,
) -> None:
    path = _file(tmp_path / "state.db", "x")
    engine = sa.create_engine(f"sqlite:///{path}")
    try:
        with engine.connect() as conn, pytest.raises(StorageError, match="no number"):
            tables.stored_schema(conn, SHAPE)
    finally:
        engine.dispose()
    with (
        closing(sqlite3.connect(path)) as raw,
        pytest.raises(StorageError, match="no number"),
    ):
        sqlite_file.schema_version(raw, OWN)


def _filled(path: Path, name: str) -> sa.Engine:
    engine = sa.create_engine(f"sqlite:///{path}")
    COUNTERS.create_all(engine, tables=[COUNTERS.tables[name]])
    with engine.begin() as conn:
        conn.execute(
            sa.insert(COUNTERS.tables[name]),
            [{"id": n, "value": "row"} for n in (1, 2, 3)],
        )
    return engine


def _aligned(
    monkeypatch: pytest.MonkeyPatch, engine: sa.Engine, name: str
) -> list[tuple[str, int]]:
    seen: list[tuple[str, int]] = []
    counted = tables.dialect.count_on_from

    def count_on_from(conn: sa.Connection, table: sa.Table, last: int) -> None:
        seen.append((table.name, last))
        counted(conn, table, last)

    monkeypatch.setattr(tables.dialect, "count_on_from", count_on_from)
    with engine.begin() as conn:
        tables.align_counter(conn, COUNTERS.tables[name], COUNTED_SHAPE)
    return seen


def test_a_key_made_without_autoincrement_true_counts_on_after_a_fill(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    engine = _filled(tmp_path / "counted.db", "counted")
    try:
        assert _aligned(monkeypatch, engine, "counted") == [("counted", 3)]
    finally:
        engine.dispose()


def test_a_plain_key_of_sqlite_counts_on_by_itself(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    engine = _filled(tmp_path / "plain.db", "plain")
    try:
        assert _aligned(monkeypatch, engine, "plain") == []
        with engine.begin() as conn:
            made = conn.execute(
                sa.insert(COUNTERS.tables["plain"]).values(value="next")
            ).inserted_primary_key
        assert made is not None and made[0] == 4
    finally:
        engine.dispose()


def test_the_key_of_a_table_of_one_row_is_left_alone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    engine = _filled(tmp_path / "one.db", "one")
    try:
        assert _aligned(monkeypatch, engine, "one") == []
    finally:
        engine.dispose()
