"""A database file at an older schema, made by the migrations up to it,
for the tests of the steps after it, the seed of schema 25 in one, and
the export of a database as bytes. And SQL as text on a ``Database``,
for a test that looks below its repositories: the one place a test hands
it SQL, on the connection of the driver beneath it, also inside
``with db.transaction():``."""

from __future__ import annotations

import io
import sqlite3
from collections.abc import Iterable, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import sqlalchemy as sa

from benethos_mailbox_common.storage import export, sqlite_file
from benethos_mailbox_service.data.models import User
from benethos_mailbox_service.data.storage import (
    Database,
    Records,
    Sealed,
    StoredSetting,
    repositories_on,
)
from benethos_mailbox_service.data.storage.sqlite.migrations import MIGRATIONS
from benethos_mailbox_service.errors import STORAGE_ERRORS

# Every table filled at schema 25, with two values an older version
# wrote that do not fit their columns: a text for a number, texts for
# bytes.
SEED = Path(__file__).parent / "data" / "storage" / "seeds" / "schema_25.sql"
# When the setting of a seed was stored.
SETTING_AT = datetime(2026, 12, 20, 22, 0, tzinfo=UTC)


def seed_25(path: Path, *, fitting: bool = False) -> Database:
    """The seed of schema 25 at ``path``, migrated. ``fitting``: without
    the values that do not fit their columns, as a move needs it."""
    raw = at_schema(path, 25)
    raw.executescript(SEED.read_text(encoding="utf-8"))
    if fitting:
        raw.execute(
            "UPDATE webhook_attempts SET events = CAST(substr(events, 2, 1) AS INTEGER)"
        )
        raw.execute(
            "UPDATE passkeys SET credential_id = CAST(credential_id AS BLOB),"
            " credential = CAST(credential AS BLOB)"
        )
    raw.close()
    return with_a_described_user(with_a_setting(Database(path)))


def with_a_setting(db: Database) -> Database:
    """``db`` with a setting and a sealed secret stored, so the tables of
    settings hold a row as every other table does. The secret is sealed
    under a key of the seed."""
    sealed = Sealed("key_seed_a", b"\x05" * 12, b"\x06" * 32)
    repositories_on(db).settings.write(
        [
            StoredSetting("connect_loopback", "true", "changed", SETTING_AT),
            StoredSetting(
                "oauth_google_client_secret", None, "changed", SETTING_AT, sealed
            ),
        ]
    )
    return db


def with_a_described_user(db: Database) -> Database:
    """``db`` with a user whose newer columns hold a value: a description
    beyond ASCII and two addresses of their own."""
    repositories_on(db).users.save(
        User(
            id="usr_described",
            name="described",
            description="Büro und Lager",
            attach_urls=["https://files.example.org/a/", "http://127.0.0.1:9000/b/"],
        )
    )
    return db


def exported(records: Records) -> bytes:
    """The export of ``records``, as bytes."""
    out = io.BytesIO()
    export.export_records(records, out)
    return out.getvalue()


def at_schema(path: Path, version: int) -> sqlite3.Connection:
    """A connection to a new database at ``path``, migrated to ``version``
    and no further. The caller fills and closes it."""
    raw = sqlite3.connect(path, isolation_level=None)
    raw.row_factory = sqlite3.Row
    raw.execute("PRAGMA foreign_keys = ON")
    MIGRATIONS.prepare(raw)
    for number in range(1, version + 1):
        raw.execute("BEGIN")
        MIGRATIONS.apply(raw, MIGRATIONS.step(number))
        raw.execute("COMMIT")
    return raw


def select(db: Database, sql: str, params: Sequence[Any] = ()) -> list[Any]:
    """The rows ``sql`` reads from ``db``, each by name and by place."""
    with sqlite_file.translated_sqlite(STORAGE_ERRORS):
        rows: list[Any] = driver(db).execute(sql, tuple(params)).fetchall()
        return rows


def value(db: Database, sql: str, params: Sequence[Any] = ()) -> Any:
    """The first value of the first row ``sql`` reads, or None."""
    with sqlite_file.translated_sqlite(STORAGE_ERRORS):
        row = driver(db).execute(sql, tuple(params)).fetchone()
    return None if row is None else row[0]


def run(db: Database, sql: str, params: Sequence[Any] = ()) -> int:
    """``sql`` on ``db``, in the transaction open or in one of its own.
    The rows it changed."""
    with sqlite_file.translated_sqlite(STORAGE_ERRORS):
        changed: int = driver(db).execute(sql, tuple(params)).rowcount
        return changed


def run_many(db: Database, sql: str, rows: Iterable[Sequence[Any]]) -> None:
    """``sql`` once for each of ``rows``, in one transaction."""
    with db.transaction(), sqlite_file.translated_sqlite(STORAGE_ERRORS):
        driver(db).executemany(sql, rows)


def driver(db: Database) -> sqlite3.Connection:
    """The connection of the driver beneath ``db``, a file of SQLite: the
    one place a test knows where it sits."""
    found: sqlite3.Connection = db._place._driver  # type: ignore[attr-defined]
    return found


def engine(db: Database) -> sa.Engine:
    """The engine of SQLAlchemy beneath ``db``."""
    return db._connection.engine


def in_transaction(db: Database) -> bool:
    """Whether the one connection of ``db`` is inside a transaction."""
    return bool(db._connection.in_transaction())


def driver_of(conn: sa.Connection) -> Any:
    """The connection of the driver beneath ``conn``."""
    return conn.connection.driver_connection


def shape(conn: sqlite3.Connection) -> dict[str, Any]:
    """The form of the tables of a SQLite database, without its rows:
    per table its columns (name, type, NOT NULL, default, place in the
    key), its references with ON DELETE, its indexes and whether it
    counts with AUTOINCREMENT. An index SQLite made for a key or a
    UNIQUE is named by where it comes from and its columns, never by
    its name, whose number follows the order in CREATE TABLE."""
    found: dict[str, Any] = {}
    tables = conn.execute(
        "SELECT name, sql FROM sqlite_master WHERE type = 'table'"
        " AND name NOT LIKE 'sqlite_%'"
    ).fetchall()
    for name, sql in tables:
        columns = [
            (r[1], r[2], r[3], r[4], r[5])
            for r in conn.execute("SELECT * FROM pragma_table_info(?)", (name,))
        ]
        refers = sorted(
            (r[3], r[2], r[4], r[6])
            for r in conn.execute("SELECT * FROM pragma_foreign_key_list(?)", (name,))
        )
        indexes = set()
        for r in conn.execute("SELECT * FROM pragma_index_list(?)", (name,)):
            index, unique, origin, partial = r[1], r[2], r[3], r[4]
            cols = tuple(
                c[2]
                for c in conn.execute(
                    "SELECT * FROM pragma_index_info(?) ORDER BY seqno", (index,)
                )
            )
            named = index if origin == "c" else origin
            indexes.add((named, unique, cols, partial))
        found[name] = {
            "columns": columns,
            "refers": refers,
            "indexes": sorted(indexes),
            "counted": "AUTOINCREMENT" in sql.upper(),
        }
    return found
