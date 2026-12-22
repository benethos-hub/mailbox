"""The revisions on PostgreSQL: a refused step leaves nothing, a step
outside a transaction runs what a transaction refuses, and a revision
that asks for a copy of the database is refused, since a server keeps
none. A database of a schema newer than this version is refused."""

from __future__ import annotations

import dataclasses
import shutil
from collections.abc import Iterator
from pathlib import Path

import pytest
import sqlalchemy as sa

from benethos_mailbox_common.storage import database as stored_database
from benethos_mailbox_common.storage import server_place as stored_place
from benethos_mailbox_common.storage.revisions import Revisions
from benethos_mailbox_common.storage.server_engine import server_engine
from benethos_mailbox_service.data.storage.sql import revisions
from benethos_mailbox_service.data.storage.sql.database import SHAPE
from benethos_mailbox_service.errors import StorageError

from ..postgres_helpers import admin, connect, database, schema, server
from ..revision_rows_helpers import (
    USERS_KEPT,
    keys_at_27,
    keys_at_28,
    links_at_28,
    links_at_29,
    users_kept_from_28,
)
from .revision_helpers import second, steps_in


@pytest.fixture
def bare() -> Iterator[sa.Connection]:
    """A connection in a schema of its own, which holds nothing yet."""
    who = admin()
    with schema() as name:
        engine = server_engine(
            host=who.host,
            port=who.port,
            database=who.database,
            role=who.user,
            password=who.password,
            search_path=name,
        )
        with engine.connect() as connection:
            yield connection
        engine.dispose()


def _held(conn: sa.Connection) -> str | None:
    meta = sa.table("meta", sa.column("key"), sa.column("value"))
    with conn.begin():
        held: str | None = conn.execute(
            sa.select(meta.c.value).where(meta.c.key == "schema_version")
        ).scalar()
    return held


def _tables(conn: sa.Connection) -> set[str]:
    with conn.begin():
        return set(sa.inspect(conn).get_table_names())


def test_schema_28_keeps_the_keys_and_lets_a_result_wait(
    bare: sa.Connection,
) -> None:
    keys_at_27(bare)
    assert keys_at_28(bare) == [("k", "{}", None), ("k2", None, "snd_1")]


def test_schema_29_lets_a_connection_own_a_link(bare: sa.Connection) -> None:
    links_at_28(bare)
    assert links_at_29(bare) == [
        ("lnk_c", None, "usr", "app-1"),
        ("lnk_t", "tok", None, None),
    ]
    with bare.begin():
        bare.exec_driver_sql("DELETE FROM users WHERE id = 'usr'")
        left = bare.exec_driver_sql("SELECT id FROM attachment_links").all()
    assert left == []


def test_the_schemas_after_28_keep_a_user_and_what_refers_to_it(
    bare: sa.Connection,
) -> None:
    assert users_kept_from_28(bare) == USERS_KEPT


def test_a_refused_step_leaves_nothing(bare: sa.Connection, tmp_path: Path) -> None:
    folder = steps_in(
        tmp_path / "versions",
        """
        def steps(self):
            op.create_table("half", sa.Column("id", sa.Text, primary_key=True))
            self.refuse("the items do not fit")
        """,
    )
    Revisions(folder).upgrade(bare, 26)
    with pytest.raises(StorageError, match="the items do not fit"):
        Revisions(folder).upgrade(bare, 27)
    assert Revisions.mark(bare) == 26
    assert _held(bare) == "26"
    assert _tables(bare) == {"meta", "items", "alembic_version"}


def test_a_concurrent_index_is_refused_inside_a_transaction(
    bare: sa.Connection, tmp_path: Path
) -> None:
    folder = steps_in(
        tmp_path / "versions",
        """
        def steps(self):
            op.create_index("items_name", "items", ["name"],
                            postgresql_concurrently=True)
        """,
    )
    Revisions(folder).upgrade(bare, 26)
    with pytest.raises(sa.exc.DBAPIError, match="inside a transaction block"):
        Revisions(folder).upgrade(bare, 27)
    bare.rollback()
    assert Revisions.mark(bare) == 26


def test_a_concurrent_index_runs_outside_a_transaction(
    bare: sa.Connection, tmp_path: Path
) -> None:
    folder = steps_in(
        tmp_path / "versions",
        """
        in_transaction = False

        def steps(self):
            op.create_index("items_name", "items", ["name"],
                            postgresql_concurrently=True)
        """,
    )
    Revisions(folder).upgrade(bare, 26)
    Revisions(folder).upgrade(bare, 27)
    assert Revisions.mark(bare) == 27
    assert _held(bare) == "27"


def test_outside_a_transaction_the_index_stays_when_the_check_fails(
    bare: sa.Connection, tmp_path: Path
) -> None:
    folder = steps_in(
        tmp_path / "versions",
        """
        in_transaction = False

        def steps(self):
            op.create_index("items_name", "items", ["name"],
                            postgresql_concurrently=True)

        def check(self):
            self.refuse("checked")
        """,
    )
    Revisions(folder).upgrade(bare, 26)
    with pytest.raises(StorageError, match="checked"):
        Revisions(folder).upgrade(bare, 27)
    assert Revisions.mark(bare) == 26
    assert _held(bare) == "26"
    with bare.begin():
        indexes = [i["name"] for i in sa.inspect(bare).get_indexes("items")]
    assert "items_name" in indexes


def test_a_revision_that_asks_for_a_copy_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A server keeps no copy: the first such revision cannot pass
    unnoticed."""
    newest = revisions.SCHEMA_VERSION
    folder = tmp_path / "versions"
    folder.mkdir()
    for released in revisions.VERSIONS.glob("r[0-9]*.py"):
        shutil.copy(released, folder / released.name)
    (folder / f"r{newest + 1:04d}_copied.py").write_text(
        second(
            """
            keeps_copy = True

            def steps(self):
                op.add_column("roles", sa.Column("note", sa.Text))
            """,
            newest + 1,
        ),
        encoding="utf-8",
    )
    with schema() as name:
        database(name).close()
        with pytest.raises(StorageError, match="asks for a copy"):
            _of(name, dataclasses.replace(SHAPE, versions=folder, newest=newest + 1))
        again = _of(name, dataclasses.replace(SHAPE, versions=folder, newest=newest))
        try:
            assert again.schema_version() == newest
        finally:
            again.close()


def test_a_database_of_a_newer_schema_is_refused() -> None:
    from psycopg import sql

    newer = revisions.SCHEMA_VERSION + 1
    with schema() as name:
        database(name).close()
        with connect() as conn:
            conn.execute(
                sql.SQL(
                    "UPDATE {}.meta SET value = {} WHERE key = 'schema_version'"
                ).format(sql.Identifier(name), sql.Literal(str(newer)))
            )
            conn.execute(
                sql.SQL("UPDATE {}.alembic_version SET version_num = {}").format(
                    sql.Identifier(name), sql.Literal(f"{newer:04d}")
                )
            )
        with pytest.raises(StorageError, match=f"schema {newer} is newer") as refused:
            database(name)
        assert f"({revisions.SCHEMA_VERSION})" in str(refused.value)


def _of(name: str, shape: stored_database.Shape) -> stored_database.Database:
    """The database of ``shape`` in the schema ``name``."""
    return stored_database.Database(
        shape, place=stored_place.ServerPlace(server(name), shape)
    )
