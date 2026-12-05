"""Schema 8: the table ``examples``, the decisions a later mail is
compared with.

An example is a category the model chose for a message and the check
kept, in a space of the agent, such as a dimension of a list, beside
the vector of the text the model read. A new mail alike enough to such
examples takes their category without a call to the model. ``model``
names the embedding model and the length of the vector: vectors of two
models are never compared, and a later command finds by it the
examples to embed anew. ``value`` is the category, ``thread_id`` keeps
a reply from counting the mail it quotes. One row per message and
space. The vector is derived from the text of a mail and treated as
that text: it goes with its message, and no reader of a server reads it.

Frozen once released.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

from benethos_mailbox_agents.store.revisions import NUMBER, TEXT, Revision


class R0008Examples(Revision):
    version = 8

    def steps(self) -> None:
        op.create_table(
            "examples",
            sa.Column("id", NUMBER, primary_key=True, nullable=True),
            sa.Column("account_id", TEXT, nullable=False),
            sa.Column("message_id", TEXT, nullable=False),
            sa.Column("thread_id", TEXT, nullable=True),
            sa.Column("space", TEXT, nullable=False),
            sa.Column("model", TEXT, nullable=False),
            sa.Column("value", TEXT, nullable=False),
            sa.Column("vector", TEXT, nullable=False),
            sa.Column("at", TEXT, nullable=False),
        )
        op.create_index(
            "examples_by_message",
            "examples",
            ["account_id", "message_id", "space"],
            unique=True,
        )
        op.create_index("examples_by_space", "examples", ["space", "model"])
        op.create_index("examples_by_time", "examples", ["at"])


revision, down_revision, upgrade = R0008Examples.alembic()

__all__ = ["down_revision", "revision", "upgrade"]
