"""Schema 34: a header of the index no longer than an index takes.

The ``Message-ID`` of a mail and those it names stand in two indexes, as
the sender wrote them. PostgreSQL takes no NUL in a text and no value of
thousands of bytes in an index, SQLite takes both. The service keeps the
digest of such a header since, and this step puts it in the place of one
the database holds: so a mail is found by it again, and a file can move
to a server. A server holds no NUL and nothing its index refused, but
headers of up to some 2,700 bytes, longer than the service keeps as they
are. No column changes.

Frozen once released.
"""

from __future__ import annotations

import hashlib

import sqlalchemy as sa
from alembic import op

from benethos_mailbox_common.storage import dialect
from benethos_mailbox_service.data.storage.sql.revisions import Revision

# As ``domain/sync/passes.py`` keeps a header, written out: a step stays
# as it was made.
LONGEST = 900


class R0034IndexHeaders(Revision):
    version = 34

    def steps(self) -> None:
        conn = op.get_bind()
        on_file = conn.dialect.name == dialect.SQLITE
        for name in ("message_index", "thread_links"):
            table = sa.table(name, sa.column("seq"), sa.column("header"))
            if on_file:
                octets = sa.cast(table.c.header, sa.LargeBinary)
                refused = sa.or_(
                    sa.func.length(octets) > LONGEST,
                    sa.func.instr(octets, sa.literal(b"\x00")) > 0,
                )
            else:
                refused = sa.func.octet_length(table.c.header) > LONGEST
            found = conn.execute(
                sa.select(table.c.seq, table.c.header).where(refused)
            ).all()
            for seq, header in found:
                digest = hashlib.sha256(header.encode("utf-8", "surrogatepass"))
                conn.execute(
                    sa.update(table)
                    .where(table.c.seq == seq)
                    .values(header=f"sha256:{digest.hexdigest()}")
                )


# What Alembic reads from the module.
revision, down_revision, upgrade = R0034IndexHeaders.alembic()
__all__ = ["down_revision", "revision", "upgrade"]
