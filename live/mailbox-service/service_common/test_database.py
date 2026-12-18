"""What the checks of the service read on the test database of our own
(``common.test_database``): the rows of a table."""

from __future__ import annotations

from common.test_database import Administrator, connected
from psycopg import sql


def rows_in(admin: Administrator, schema: str, table: str) -> int:
    """How many rows ``table`` of ``schema`` holds."""
    with connected(admin) as conn:
        found = conn.execute(
            sql.SQL("SELECT count(*) FROM {}.{}").format(
                sql.Identifier(schema), sql.Identifier(table)
            )
        ).fetchone()
    return int(found[0]) if found else 0
