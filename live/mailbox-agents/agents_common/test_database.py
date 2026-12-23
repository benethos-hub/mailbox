"""What the checks of the agents do on the test database of our own
(``common.test_database``): the databases and roles a check made
dropped at its end."""

from __future__ import annotations

import psycopg
from common.run import polled
from common.test_database import Administrator, connected
from psycopg import sql


def _answers(admin: Administrator) -> bool:
    try:
        with connected(admin):
            return True
    except psycopg.OperationalError:
        return False


def dropped(admin: Administrator, databases: list[str], roles: list[str]) -> None:
    """The databases and then the roles gone, those not there skipped.
    A server just started again is waited for."""
    polled(lambda: _answers(admin), tries=30, pause=1.0)
    with connected(admin) as conn:
        for name in databases:
            conn.execute(
                sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(
                    sql.Identifier(name)
                )
            )
        for name in roles:
            conn.execute(sql.SQL("DROP ROLE IF EXISTS {}").format(sql.Identifier(name)))
