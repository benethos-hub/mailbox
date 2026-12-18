"""Schema 29: a link to an attachment may belong to a connection.

A link was made with an API token alone, and ``attachment_links``
referred to the token. A connected app makes one too: such a link keeps
its user and the app's id instead of a token. ``token_id`` may be empty
now, ``user_id`` refers to the user and goes with it, ``connection``
holds the app's id. A link has a token, or a user and a connection.

SQLite cannot drop NOT NULL from a column, so there the table is built
anew with its rows. No other table refers to it.

Frozen once released.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

from benethos_mailbox_service.data.storage.sql.revisions import TEXT, Revision

# The name PostgreSQL gives the reference of a table made by the
# definitions, so both ways end alike. SQLite keeps it in the table.
USER_KEY = "attachment_links_user_id_fkey"


class R0029ConnectionLinks(Revision):
    version = 29

    def steps(self) -> None:
        with op.batch_alter_table("attachment_links") as table:
            table.alter_column("token_id", existing_type=TEXT, nullable=True)
            table.add_column(
                sa.Column(
                    "user_id",
                    TEXT,
                    sa.ForeignKey("users.id", ondelete="CASCADE", name=USER_KEY),
                    nullable=True,
                )
            )
            table.add_column(sa.Column("connection", TEXT, nullable=True))


# What Alembic reads from the module.
revision, down_revision, upgrade = R0029ConnectionLinks.alembic()
__all__ = ["down_revision", "revision", "upgrade"]
