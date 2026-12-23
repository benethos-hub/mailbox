"""Schema 35: no NUL in a record of the audit.

What a caller typed, such as the address of an account that could not be
connected, stands in the audit. PostgreSQL takes no NUL in a text,
SQLite does. The audit writes a control character as its escape since,
and this step does so with the NUL of a record a file holds, so the file
can move to a server. No column changes, and no other character. A
database on a server holds none.

The other texts of a record are the service's own: an id, a name of the
catalogue, a time, an address of the network.

Frozen once released.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

from benethos_mailbox_common.storage import dialect
from benethos_mailbox_service.data.storage.sql.revisions import Revision

# The texts of a record that hold what was typed, and the most characters
# ``domain/activity/audit.py`` keeps of each, written out: a step stays
# as it was made. None is not cut.
TYPED = {"user_name": None, "record": 200, "detail": 8000}


def _written(value: str, most: int | None) -> str:
    text = value.replace("\x00", "\\x00")
    if most is None or len(text) <= most:
        return text
    end = most // 2
    left_out = len(text) - most
    return f"{text[: most - end]} … {left_out} characters … {text[-end:]}"


class R0035AuditNul(Revision):
    version = 35

    def steps(self) -> None:
        conn = op.get_bind()
        if conn.dialect.name != dialect.SQLITE:
            return
        table = sa.table("activity", sa.column("id"), *map(sa.column, TYPED))
        for name, most in TYPED.items():
            typed = table.c[name]
            octets = sa.cast(typed, sa.LargeBinary)
            found = conn.execute(
                sa.select(table.c.id, typed).where(
                    sa.func.instr(octets, sa.literal(b"\x00")) > 0
                )
            ).all()
            for record_id, value in found:
                conn.execute(
                    sa.update(table)
                    .where(table.c.id == record_id)
                    .values({name: _written(value, most)})
                )


# What Alembic reads from the module.
revision, down_revision, upgrade = R0035AuditNul.alembic()
__all__ = ["down_revision", "revision", "upgrade"]
