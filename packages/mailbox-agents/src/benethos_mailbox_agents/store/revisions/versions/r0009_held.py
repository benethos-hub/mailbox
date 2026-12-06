"""Schema 9: why an action was recorded and not carried out.

The column ``held`` of ``actions`` names why an action was held:
``hold``, its group is held by the list, ``sender_check``, the sender
check did not pass where the rule asks for a passed one, or ``stage``,
the stage of the agent or of the entry does not carry it out. It is
empty for an action carried out and for every row written before, whose
reason is not known.

Frozen once released.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

from benethos_mailbox_agents.store.revisions import TEXT, Revision


class R0009Held(Revision):
    version = 9

    def steps(self) -> None:
        op.add_column("actions", sa.Column("held", TEXT, nullable=True))


revision, down_revision, upgrade = R0009Held.alembic()

__all__ = ["down_revision", "revision", "upgrade"]
