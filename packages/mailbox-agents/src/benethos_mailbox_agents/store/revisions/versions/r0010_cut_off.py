"""Schema 10: a message whose effect an upstream away cut off.

The column ``cut_off`` of ``messages`` is 1 while some of a message's
actions may be taken and the rest are not: ``filing`` moved it out of
the inbox, and setting its keyword failed as the service was away. The
worker goes on to its effect then without asking ``admit``, which would
refuse it outside the inbox. Kept in the state file, it holds over a
restart of the worker as well. It is 0 for every row written before.

Frozen once released.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

from benethos_mailbox_agents.store.revisions import NUMBER, Revision


class R0010CutOff(Revision):
    version = 10

    def steps(self) -> None:
        op.add_column(
            "messages",
            sa.Column(
                "cut_off",
                NUMBER,
                nullable=False,
                server_default=sa.literal_column("0"),
            ),
        )


revision, down_revision, upgrade = R0010CutOff.alembic()

__all__ = ["down_revision", "revision", "upgrade"]
