"""A database an older service runs on is migrated by no newer version: a
command of it, such as a backup "before the update", would leave the
running service a database it cannot start on again."""

from __future__ import annotations

from pathlib import Path

import pytest

from benethos_mailbox_service.data.storage import SCHEMA_VERSION, Database
from benethos_mailbox_service.errors import StorageInUseError

from ...schema_helpers import at_schema


@pytest.mark.parametrize("schema", [26, 29, SCHEMA_VERSION - 1])
def test_a_waiting_revision_is_refused_while_a_service_runs(
    tmp_path: Path, schema: int
) -> None:
    path = tmp_path / "used.db"
    older = Database(path, schema=schema)
    with older.serving() as held:
        assert held
        with pytest.raises(StorageInUseError, match=f"of schema {schema}: stop it"):
            Database(path)
        assert older.schema_version() == schema
    older.close()
    newer = Database(path)
    assert newer.schema_version() == SCHEMA_VERSION
    newer.close()


def test_the_steps_of_an_old_file_are_refused_as_well(tmp_path: Path) -> None:
    path = tmp_path / "old.db"
    at_schema(path, 24).close()
    # What a running service holds, whatever its version.
    older = Database(path, schema=24, keep_copy=False)
    with older.serving():
        with pytest.raises(StorageInUseError, match="of schema 24"):
            Database(path)
        assert older.schema_version() == 24
    older.close()
    assert [p.name for p in tmp_path.iterdir() if "before" in p.name] == []


def test_beside_a_service_of_this_version_a_command_opens_the_database(
    tmp_path: Path,
) -> None:
    path = tmp_path / "same.db"
    service = Database(path)
    with service.serving():
        command = Database(path)
        assert command.migrated is None
        command.close()
    service.close()
