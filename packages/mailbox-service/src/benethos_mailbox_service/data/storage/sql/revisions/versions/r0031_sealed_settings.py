"""Schema 31: the settings that are secrets.

A setting that is a secret, the client secret of a Microsoft app or of
a Google client, is not kept as JSON in ``settings``: its row there
says where it came from and holds no value. The value is sealed under
the data key in ``sealed_settings``, one row per setting with the key
it was sealed with, its nonce and its ciphertext. The key stays: a key
in use by a sealed value is never removed.

Frozen once released.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

from benethos_mailbox_service.data.storage.sql.revisions import BYTES, TEXT, Revision

# The name PostgreSQL gives the reference of a table made by the
# definitions, so both ways end alike. SQLite keeps it in the table.
KEY = "sealed_settings_key_id_fkey"


class R0031SealedSettings(Revision):
    version = 31

    def steps(self) -> None:
        op.create_table(
            "sealed_settings",
            sa.Column("id", TEXT, primary_key=True, nullable=False),
            sa.Column(
                "key_id",
                TEXT,
                sa.ForeignKey("keys.key_id", name=KEY),
                nullable=False,
            ),
            sa.Column("nonce", BYTES, nullable=False),
            sa.Column("ciphertext", BYTES, nullable=False),
            sa.Column("changed_at", TEXT, nullable=False),
        )


# What Alembic reads from the module.
revision, down_revision, upgrade = R0031SealedSettings.alembic()
__all__ = ["down_revision", "revision", "upgrade"]
