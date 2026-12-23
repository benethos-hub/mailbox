"""What the tests of the state file share: a look at the file itself,
past the store."""

from __future__ import annotations

import sqlite3
from contextlib import closing
from pathlib import Path


def read(path: Path, sql: str) -> list[tuple[object, ...]]:
    with closing(sqlite3.connect(path)) as db:
        return db.execute(sql).fetchall()
