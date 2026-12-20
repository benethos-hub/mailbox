"""Schema 30: the settings the database rules.

Settings that can change while the service runs are kept in the table
``settings``, one row per setting: its value as JSON, NULL while the
default applies, where it came from, and when it changed. ``meta``
names the source of those settings under ``settings_source``:
``database``, or ``configuration`` for the environment and the
settings file, as before.

A database without a user is a new installation: its source is the
database from the start. An installation in use has a user, keeps the
configuration and changes nothing until its settings are imported. The
row is written in both cases, so a backup and a move carry the source
along and a restore into a new database does not take that one's.

Frozen once released.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

from benethos_mailbox_service.data.storage.sql.revisions import TEXT, Revision

# The row of ``meta`` that names the source of the settings.
SOURCE = "settings_source"


class R0030Settings(Revision):
    version = 30

    def steps(self) -> None:
        op.create_table(
            "settings",
            sa.Column("id", TEXT, primary_key=True, nullable=False),
            sa.Column("value", TEXT, nullable=True),
            sa.Column("origin", TEXT, nullable=False),
            sa.Column("changed_at", TEXT, nullable=False),
        )
        users = self.conn.execute(
            sa.select(sa.func.count()).select_from(sa.table("users"))
        ).scalar()
        meta = sa.table("meta", sa.column("key"), sa.column("value"))
        self.conn.execute(
            sa.insert(meta).values(
                key=SOURCE, value="configuration" if users else "database"
            )
        )


# What Alembic reads from the module.
revision, down_revision, upgrade = R0030Settings.alembic()
__all__ = ["down_revision", "revision", "upgrade"]
