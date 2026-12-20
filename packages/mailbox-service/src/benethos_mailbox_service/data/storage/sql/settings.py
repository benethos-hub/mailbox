"""The settings the database rules, in SQL: the rows in ``settings``, the
source and the counter in ``meta``."""

from __future__ import annotations

from collections.abc import Sequence
from typing import TYPE_CHECKING

import sqlalchemy as sa

from benethos_mailbox_common.storage import dialect

from ....common.clock import iso, parse_iso
from ..settings import SettingsState, Source, StoredSetting
from .schema import meta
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
            found = conn.execute(
                sa.select(meta.c.key, meta.c.value).where(
                    meta.c.key.in_((SOURCE, COUNTER))
                )
            ).all()
            rows = conn.execute(sa.select(rows_of)).mappings().all()
        held = {key: value for key, value in found}
        return SettingsState(
            "database" if held.get(SOURCE) == "database" else "configuration",
            {row["id"]: _row(row) for row in rows},
            int(held.get(COUNTER) or 0),
        )

    def counter(self) -> int:
        with self._db.connected() as conn:
            value = conn.execute(
                sa.select(meta.c.value).where(meta.c.key == COUNTER)
            ).scalar()
        return int(value or 0)

    def write(
        self, rows: Sequence[StoredSetting], *, source: Source | None = None
    ) -> None:
        with self._db.connected() as conn:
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
            if source is not None:
                _put(conn, SOURCE, source)
            counted = conn.execute(
                sa.select(meta.c.value).where(meta.c.key == COUNTER)
            ).scalar()
            _put(conn, COUNTER, str(int(counted or 0) + 1))


def _put(conn: sa.Connection, key: str, value: str) -> None:
    conn.execute(
        dialect.insert_or_update(meta, ["key"], None, conn.dialect).values(
            key=key, value=value
        )
    )


def _row(row: sa.RowMapping) -> StoredSetting:
    return StoredSetting(
        name=row["id"],
        value=row["value"],
        origin=row["origin"],
        changed_at=parse_iso(row["changed_at"]),
    )
