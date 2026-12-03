"""Schema 6: two columns of ``actions`` for a forward that is sent.

``made`` holds the id of what an action made: for ``draft_forward`` the
id of the draft, so the send that follows sends that draft and no other,
for ``send_forward`` the id of the job of the outbox that sends it.
``ended`` holds how a send ended, once the outbox has an end for it:
``sent``, ``failed``, ``unknown``, ``cancelled`` or ``gone``. Both are
empty for every other action and for every row written before.

Frozen once released.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

from benethos_mailbox_agents.store.revisions import TEXT, Revision


class R0006Sends(Revision):
    version = 6

    def steps(self) -> None:
        op.add_column("actions", sa.Column("made", TEXT, nullable=True))
        op.add_column("actions", sa.Column("ended", TEXT, nullable=True))


revision, down_revision, upgrade = R0006Sends.alembic()

__all__ = ["down_revision", "revision", "upgrade"]
