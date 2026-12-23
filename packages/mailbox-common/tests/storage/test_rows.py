"""The rows of one table by their id."""

from __future__ import annotations

from typing import Any, NoReturn

import pytest
import sqlalchemy as sa

from benethos_mailbox_common.storage.errors import OWN
from benethos_mailbox_common.storage.rows import SqlRows


class _Unasked:
    """A database that must not be asked."""

    errors = OWN

    def connected(self) -> NoReturn:
        raise AssertionError("the database was asked")


@pytest.mark.parametrize("odd", ["a\x00b", "\ud800", "a\udfffb"])
def test_an_id_no_row_may_hold_is_missing_and_never_asked_for(odd: str) -> None:
    """A NUL, which PostgreSQL would refuse and SQLite not find, and half
    a surrogate pair, which the driver of neither can write."""
    database: Any = _Unasked()
    table = sa.Table("accounts", sa.MetaData(), sa.Column("id", sa.Text))
    rows = SqlRows(database, table, "account", dict, order=[table.c.id])
    missing = type(OWN.missing("account", "a"))
    change = sa.delete(table).where(table.c.id == odd)
    for ask in (
        lambda: rows.get(odd),
        lambda: rows.delete(odd),
        lambda: rows.must_change(change, odd),
    ):
        with pytest.raises(missing, match="account"):
            ask()
    assert rows.exists(odd) is False
