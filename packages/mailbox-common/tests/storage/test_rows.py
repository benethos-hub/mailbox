"""The rows of one table by their id."""

from __future__ import annotations

from typing import Any, NoReturn

import pytest
import sqlalchemy as sa

from benethos_mailbox_common.storage.errors import OWN
from benethos_mailbox_common.storage.rows import SqlRows

from .shape_helpers import METADATA


class _Unasked:
    """A database that must not be asked."""

    errors = OWN

    def connected(self) -> NoReturn:
        raise AssertionError("the database was asked")


def test_an_id_with_a_nul_is_missing_and_never_asked_for() -> None:
    """PostgreSQL would refuse the question, SQLite find no row."""
    database: Any = _Unasked()
    table: sa.Table = METADATA.tables["meta"]
    rows = SqlRows(database, table, "account", dict, order=[table.c.key])
    missing = type(OWN.missing("account", "a"))
    with pytest.raises(missing, match="account"):
        rows.get("a\x00b")
