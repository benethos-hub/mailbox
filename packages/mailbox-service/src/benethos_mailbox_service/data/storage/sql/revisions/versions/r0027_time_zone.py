"""Schema 27: the time zone a user chose for the UI.

``users.time_zone`` holds a name of the IANA database, such as
Europe/Berlin, that the UI shows and reads the user's times in. Empty
while the user has chosen none: the UI then takes the zone of the
browser, and UTC without one. It is a preference of the UI, not part of
the user the API answers with.

Frozen once released.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

from benethos_mailbox_service.data.storage.sql.revisions import TEXT, Revision


class R0027TimeZone(Revision):
    version = 27

    def steps(self) -> None:
        op.add_column("users", sa.Column("time_zone", TEXT, nullable=True))


# What Alembic reads from the module.
revision, down_revision, upgrade = R0027TimeZone.alembic()
__all__ = ["down_revision", "revision", "upgrade"]
