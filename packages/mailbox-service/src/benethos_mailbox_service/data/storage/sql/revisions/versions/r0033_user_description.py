"""Schema 33: a description of a user.

A user may carry one line of free text that says what it is or is for,
shown under its name. ``description`` is empty for every user made
before.

Frozen once released.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

from benethos_mailbox_service.data.storage.sql.revisions import TEXT, Revision


class R0033UserDescription(Revision):
    version = 33

    def steps(self) -> None:
        with op.batch_alter_table("users") as table:
            table.add_column(sa.Column("description", TEXT, nullable=True))


# What Alembic reads from the module.
revision, down_revision, upgrade = R0033UserDescription.alembic()
__all__ = ["down_revision", "revision", "upgrade"]
