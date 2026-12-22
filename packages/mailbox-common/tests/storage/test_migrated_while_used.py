"""A database a program runs on is migrated by nobody but the program
itself: one of an older version could not start on it again."""

from __future__ import annotations

from pathlib import Path

import pytest

from benethos_mailbox_common.storage import locks, sqlite_file
from benethos_mailbox_common.storage.database import Database
from benethos_mailbox_common.storage.errors import StorageInUseError
from benethos_mailbox_common.storage.shape import Shape

from .revision_helpers import first_in, program, steps_in

STEP = """
    def steps(self):
        op.add_column("items", sa.Column("size", sa.Integer))
"""


@pytest.fixture
def path(tmp_path: Path) -> Path:
    """A database of the older version, at schema 26."""
    path = tmp_path / "program.db"
    Database(program(first_in(tmp_path / "versions")), path).close()
    return path


@pytest.fixture
def older(tmp_path: Path) -> Shape:
    return program(first_in(tmp_path / "versions"))


@pytest.fixture
def newer(tmp_path: Path) -> Shape:
    return program(steps_in(tmp_path / "newer", STEP), newest=27)


def test_a_revision_is_refused_while_a_program_runs(
    path: Path, older: Shape, newer: Shape
) -> None:
    running = Database(older, path)
    with running.serving() as alone:
        assert alone
        said = "another test program runs on this database, which is of schema 26"
        with pytest.raises(StorageInUseError, match=f"{said}: stop it .* to 27"):
            Database(newer, path)
        assert running.schema_version() == 26
    running.close()

    migrated = Database(newer, path)
    assert migrated.schema_version() == 27
    # The lock was held for the migration alone.
    with migrated.serving() as alone:
        assert alone
    migrated.close()


def test_the_program_itself_migrates_under_its_own_lock(
    path: Path, newer: Shape
) -> None:
    """``locked``: the caller holds it already, and would be refused by
    itself."""
    with locks.exclusive_lock(sqlite_file.lock_file(path)):
        with pytest.raises(StorageInUseError):
            Database(newer, path)
        migrated = Database(newer, path, locked=True)
        assert migrated.migrated is not None
        assert (migrated.migrated.before, migrated.migrated.after) == (26, 27)
        migrated.close()
    with sqlite_file.file_serving(path) as alone:
        assert alone


def test_a_database_with_nothing_to_migrate_opens_beside_a_program(
    path: Path, older: Shape
) -> None:
    running = Database(older, path)
    with running.serving():
        beside = Database(older, path)
        assert beside.migrated is None
        beside.close()
    running.close()
