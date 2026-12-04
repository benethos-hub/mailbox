"""Schema 7: two columns of ``passes`` for a loop that waits for its
gateway.

``waiting`` holds the code of the error the loop waits after, such as
``budget_spent`` for a gateway key whose budget is spent, and
``waiting_since`` when it began to wait for it. Both are empty while the
loop waits for nothing, so ``status``, a process of its own, can say why
the agent stands.

Frozen once released.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

from benethos_mailbox_agents.store.revisions import TEXT, Revision


class R0007Waiting(Revision):
    version = 7

    def steps(self) -> None:
        op.add_column("passes", sa.Column("waiting", TEXT, nullable=True))
        op.add_column("passes", sa.Column("waiting_since", TEXT, nullable=True))


revision, down_revision, upgrade = R0007Waiting.alembic()

__all__ = ["down_revision", "revision", "upgrade"]
