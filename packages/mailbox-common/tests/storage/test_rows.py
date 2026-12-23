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


def test_an_id_with_a_nul_is_missing_and_never_asked_for() -> None:
    """PostgreSQL would refuse the question, SQLite find no row."""
    database: Any = _Unasked()
    table = sa.Table("accounts", sa.MetaData(), sa.Column("id", sa.Text))
    rows = SqlRows(database, table, "account", dict, order=[table.c.id])
    missing = type(OWN.missing("account", "a"))
    change = sa.delete(table).where(table.c.id == "a\x00b")
    for ask in (
        lambda: rows.get("a\x00b"),
        lambda: rows.delete("a\x00b"),
        lambda: rows.must_change(change, "a\x00b"),
    ):
        with pytest.raises(missing, match="account"):
            ask()
    assert rows.exists("a\x00b") is False
