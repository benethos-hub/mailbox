"""Schema 12: the accounts the cursor of the feed stands for.

The service leaves the changes of an account the user is not granted out
of the feed without a word, and the place it answers moves past them. So
the cursor says beside its place which accounts it was read for, as a
JSON list of their ids in the column ``accounts`` of ``cursor``: one of
them that is gone at the next read is owed its mail, also after a
restart. It is empty for a cursor written before, which knows none.

Frozen once released.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

from benethos_mailbox_agents.store.revisions import TEXT, Revision


class R0012CursorAccounts(Revision):
    version = 12

    def steps(self) -> None:
        op.add_column("cursor", sa.Column("accounts", TEXT, nullable=True))


revision, down_revision, upgrade = R0012CursorAccounts.alembic()

__all__ = ["down_revision", "revision", "upgrade"]
