"""The settings the database rules, in SQL: the rows in ``settings``, a
secret's sealed value in ``sealed_settings``, the source and the
counter in ``meta``."""

from __future__ import annotations

from collections.abc import Sequence
from typing import TYPE_CHECKING

import sqlalchemy as sa

from benethos_mailbox_common.storage import dialect

from ....common.clock import iso, parse_iso
from ....errors import ConflictError
from ..settings import MOVED, SettingsState, Source, StoredSetting
from ..webhooks import Sealed
from .schema import meta, sealed_settings
from .schema import settings as rows_of

if TYPE_CHECKING:
    from .database import Database

# The rows of ``meta`` for the source and the counter. A database made
# before schema 30 took its settings from the configuration.
SOURCE = "settings_source"
COUNTER = "settings_changes"


class SqlSettingsRepository:
    def __init__(self, db: Database) -> None:
        self._db = db

    def state(self) -> SettingsState:
        with self._db.connected() as conn:
            while True:
                found = _state(conn)
                # On a server each statement sees what was committed until
                # then: a write in between is read again as a whole.
                if _counted(conn) == found.counter:
                    return found

    def counter(self) -> int:
        with self._db.connected() as conn:
            return _counted(conn)

    def write(
        self,
        rows: Sequence[StoredSetting],
        *,
        source: Source | None = None,
        at: int | None = None,
    ) -> None:
        with self._db.connected() as conn:
            # First of all: on a server the row of the counter holds a
            # second writer until this one is done.
            _count(conn, at)
            for row in rows:
                put = dialect.insert_or_update(rows_of, ["id"], None, conn.dialect)
                conn.execute(
                    put.values(
                        id=row.name,
                        value=row.value,
                        origin=row.origin,
                        changed_at=iso(row.changed_at),
                    )
                )
                _seal(conn, row)
            if source is not None:
                _put(conn, SOURCE, source)


def _state(conn: sa.Connection) -> SettingsState:
    held = {
        key: value
        for key, value in conn.execute(
            sa.select(meta.c.key, meta.c.value).where(meta.c.key.in_((SOURCE, COUNTER)))
        )
    }
    rows = conn.execute(sa.select(rows_of)).mappings().all()
    sealed = {
        row["id"]: Sealed(row["key_id"], row["nonce"], row["ciphertext"])
        for row in conn.execute(sa.select(sealed_settings)).mappings()
    }
    return SettingsState(
        "database" if held.get(SOURCE) == "database" else "configuration",
        {row["id"]: _row(row, sealed.get(row["id"])) for row in rows},
        int(held.get(COUNTER) or 0),
    )


def _counted(conn: sa.Connection) -> int:
    value = conn.execute(sa.select(meta.c.value).where(meta.c.key == COUNTER)).scalar()
    return int(value or 0)


def _count(conn: sa.Connection, at: int | None) -> None:
    """The counter raised by one, by the database itself, so of two who
    write at once neither takes the other's number. ``at``: only from
    there, else ConflictError."""
    conn.execute(
        dialect.insert_or_skip(meta, conn.dialect).values(key=COUNTER, value="0")
    )
    raised = sa.cast(sa.cast(meta.c.value, sa.BigInteger) + 1, sa.Text)
    written = sa.update(meta).where(meta.c.key == COUNTER).values(value=raised)
    if at is not None:
        written = written.where(meta.c.value == str(at))
    if conn.execute(written).rowcount != 1:
        raise ConflictError(MOVED)


def _put(conn: sa.Connection, key: str, value: str) -> None:
    conn.execute(
        dialect.insert_or_update(meta, ["key"], None, conn.dialect).values(
            key=key, value=value
        )
    )


def _seal(conn: sa.Connection, row: StoredSetting) -> None:
    """The sealed value of ``row`` in place of the one stored, or none."""
    conn.execute(sa.delete(sealed_settings).where(sealed_settings.c.id == row.name))
    if row.sealed is not None:
        conn.execute(
            sa.insert(sealed_settings).values(
                id=row.name,
                key_id=row.sealed.key_id,
                nonce=row.sealed.nonce,
                ciphertext=row.sealed.ciphertext,
                changed_at=iso(row.changed_at),
            )
        )


def _row(row: sa.RowMapping, sealed: Sealed | None) -> StoredSetting:
    return StoredSetting(
        name=row["id"],
        value=row["value"],
        origin=row["origin"],
        changed_at=parse_iso(row["changed_at"]),
        sealed=sealed,
    )
