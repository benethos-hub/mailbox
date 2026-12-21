"""Schema 32: a user's own addresses to fetch a file from.

The MCP server fetches a file to attach for a caller from the addresses
the installation allows and from those of the caller's user. A user
keeps that list as JSON in ``attach_urls``, empty for every user made
before.

Frozen once released.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

from benethos_mailbox_service.data.storage.sql.revisions import TEXT, Revision


class R0032UserAttachUrls(Revision):
    version = 32

    def steps(self) -> None:
        with op.batch_alter_table("users") as table:
            table.add_column(
                sa.Column("attach_urls", TEXT, nullable=False, server_default="[]")
            )


# What Alembic reads from the module.
revision, down_revision, upgrade = R0032UserAttachUrls.alembic()
__all__ = ["down_revision", "revision", "upgrade"]
