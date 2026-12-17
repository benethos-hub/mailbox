"""Schema 28: an Idempotency-Key that points at the record of its send.

A direct send with an ``Idempotency-Key`` keeps the id of its record in
the audit of sends under the key, written in one transaction with the
record before the mail server is called. A retry with the key then
answers from that record when no result is kept: a send that went out
is not sent again, and one whose outcome cannot be told is not either.
``idempotency.send_id`` holds the id, and ``idempotency.result`` may be
empty while only the send is known.

SQLite cannot drop NOT NULL from a column, so there the table is built
anew with its rows. No other table refers to it.

Frozen once released.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

from benethos_mailbox_service.data.storage.sql.revisions import TEXT, Revision


class R0028SendKeys(Revision):
    version = 28

    def steps(self) -> None:
        with op.batch_alter_table("idempotency") as table:
            table.alter_column("result", existing_type=TEXT, nullable=True)
            table.add_column(sa.Column("send_id", TEXT, nullable=True))


# What Alembic reads from the module.
revision, down_revision, upgrade = R0028SendKeys.alembic()
__all__ = ["down_revision", "revision", "upgrade"]
