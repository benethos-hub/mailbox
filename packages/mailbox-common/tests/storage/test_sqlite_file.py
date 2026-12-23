"""A file or its bytes checked for a database of a program: whatever is
wrong is said by its rule."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from benethos_mailbox_common.storage import sqlite_file


def _file(path: Path, version: str) -> Path:
    made = sqlite3.connect(path)
    made.execute("CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT)")
    made.execute("INSERT INTO meta VALUES ('schema_version', ?)", (version,))
    made.commit()
    made.close()
    return path


def test_the_schema_of_a_file_and_of_its_bytes(tmp_path: Path) -> None:
    path = _file(tmp_path / "a.db", "3")
    assert sqlite_file.inspect_file(path, "service") == 3
    assert sqlite_file.inspect_bytes(path.read_bytes(), "service") == 3


def test_no_bytes_are_no_database() -> None:
    with pytest.raises(ValueError, match="not a database: it is empty"):
        sqlite_file.inspect_bytes(b"", "service")


def test_a_schema_that_is_no_number_is_not_repeated(tmp_path: Path) -> None:
    path = _file(tmp_path / "a.db", "three")
    with pytest.raises(ValueError, match="schema_version is no number") as raised:
        sqlite_file.inspect_file(path, "service")
    assert "three" not in str(raised.value)
