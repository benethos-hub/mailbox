"""Schema 11: the counting keys of a state moved to a server count on.

``storage move`` wrote the rows of ``steps``, ``actions``, ``calls``
and ``examples`` with their numbers and left the sequence of each key
of PostgreSQL at its start. The next row then took a number a moved row
held and was refused, until as many attempts had failed as the table
held rows. This sets each sequence on to the highest number its rows
hold. It never lowers one, so a state that never moved stays as it is.
On SQLite a key counts on from its highest row by itself, and there is
nothing to do. No table changes.

Frozen once released.
"""

from __future__ import annotations

import sqlalchemy as sa

from benethos_mailbox_agents.store.revisions import (
    NUMBER,
    POSTGRESQL,
    Revision,
    count_on_from,
)

# The tables whose key counts, each with only that key, as the step
# reads them.
_COUNTED = sa.MetaData()
_TABLES = [
    sa.Table(name, _COUNTED, sa.Column("id", NUMBER, primary_key=True))
    for name in ("steps", "actions", "calls", "examples")
]


class R0011Counters(Revision):
    version = 11

    def steps(self) -> None:
        conn = self.conn
        if conn.dialect.name != POSTGRESQL:
            return
        for table in _TABLES:
            top = conn.execute(sa.select(sa.func.max(table.c.id))).scalar()
            if top is not None:
                count_on_from(conn, table, int(top))


revision, down_revision, upgrade = R0011Counters.alembic()

__all__ = ["down_revision", "revision", "upgrade"]
