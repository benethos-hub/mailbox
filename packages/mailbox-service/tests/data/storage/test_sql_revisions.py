"""The revisions of the service: they go on where its old steps end,
each writes its number, a database the old steps made is kept, and
none released is changed. How a revision runs is held by the tests of
mailbox-common (``tests/storage/test_revisions.py``)."""

from __future__ import annotations

import hashlib
import importlib.util
import re
import sqlite3
from collections.abc import Iterator
from pathlib import Path

import pytest
import sqlalchemy as sa

from benethos_mailbox_common.storage import revision
from benethos_mailbox_common.storage.file_place import sqlite_engine
from benethos_mailbox_common.storage.revisions import Revisions
from benethos_mailbox_common.values import text
from benethos_mailbox_service.common import shown_text
from benethos_mailbox_service.data.storage import Database
from benethos_mailbox_service.data.storage.sql import revisions
from benethos_mailbox_service.data.storage.sqlite.migrations import MIGRATIONS
from benethos_mailbox_service.domain.activity.audit import (
    LONGEST_DETAIL,
    LONGEST_RECORD,
)
from benethos_mailbox_service.domain.sync.passes import indexed
from benethos_mailbox_service.errors import StorageError

from ...revision_rows_helpers import (
    USERS_KEPT,
    keys_at_27,
    keys_at_28,
    links_at_28,
    links_at_29,
    users_kept_from_28,
)
from ...schema_helpers import at_schema, driver_of, run, select, value


@pytest.fixture
def conn() -> Iterator[sa.Connection]:
    driver = sqlite3.connect(":memory:", check_same_thread=False, isolation_level=None)
    engine = sqlite_engine(lambda: driver)
    with engine.connect() as connection:
        yield connection
    engine.dispose()
    driver.close()


def test_the_revisions_go_on_where_the_old_steps_end() -> None:
    numbers = revisions.REVISIONS.numbers()
    assert numbers[0] == revisions.BASELINE == MIGRATIONS.schema_version
    assert numbers == list(range(numbers[0], numbers[-1] + 1))
    assert numbers[-1] == revisions.SCHEMA_VERSION


def test_every_revision_writes_its_number_into_meta(conn: sa.Connection) -> None:
    for number in revisions.REVISIONS.numbers():
        revisions.REVISIONS.upgrade(conn, number)
        assert Revisions.mark(conn) == number
        with conn.begin():
            held = conn.exec_driver_sql(
                "SELECT value FROM meta WHERE key = 'schema_version'"
            ).scalar()
        assert held == str(number)


def test_a_database_the_old_steps_made_is_marked_and_kept(tmp_path: Path) -> None:
    path = tmp_path / "old.db"
    raw = at_schema(path, revisions.BASELINE)
    raw.execute(
        "INSERT INTO roles (id, grants, service, position) VALUES ('r', '[]', '[]', 1)"
    )
    raw.close()
    db = Database(path)
    # Marked at the baseline, then brought on by the revisions after it.
    assert db.migrated is not None
    newest = revisions.SCHEMA_VERSION
    assert (db.migrated.before, db.migrated.after) == (26, newest)
    assert value(db, "SELECT version_num FROM alembic_version") == f"{newest:04d}"
    assert [r[0] for r in select(db, "SELECT id FROM roles")] == ["r"]
    db.close()
    again = Database(path)
    assert again.migrated is None
    assert [r[0] for r in select(again, "SELECT id FROM roles")] == ["r"]
    again.close()


def test_schema_28_keeps_the_keys_and_lets_a_result_wait(
    conn: sa.Connection,
) -> None:
    keys_at_27(conn)
    assert keys_at_28(conn) == [("k", "{}", None), ("k2", None, "snd_1")]
    with conn.begin():
        held = conn.exec_driver_sql("PRAGMA foreign_key_list(idempotency)").all()
    assert [(r[2], r[6]) for r in held] == [("accounts", "CASCADE")]


def test_schema_29_lets_a_connection_own_a_link(conn: sa.Connection) -> None:
    links_at_28(conn)
    assert links_at_29(conn) == [
        ("lnk_c", None, "usr", "app-1"),
        ("lnk_t", "tok", None, None),
    ]
    with conn.begin():
        held = conn.exec_driver_sql("PRAGMA foreign_key_list(attachment_links)").all()
    assert sorted((r[2], r[3], r[6]) for r in held) == [
        ("accounts", "account_id", "CASCADE"),
        ("tokens", "token_id", "CASCADE"),
        ("users", "user_id", "CASCADE"),
    ]


def _source(conn: sa.Connection) -> object:
    with conn.begin():
        return conn.exec_driver_sql(
            "SELECT value FROM meta WHERE key = 'settings_source'"
        ).scalar()


def test_schema_30_makes_the_database_the_source_of_a_new_installation(
    conn: sa.Connection,
) -> None:
    revisions.REVISIONS.upgrade(conn, 30)
    assert _source(conn) == "database"


def test_schema_30_leaves_an_installation_in_use_on_its_configuration(
    conn: sa.Connection,
) -> None:
    revisions.REVISIONS.upgrade(conn, 29)
    with conn.begin():
        conn.exec_driver_sql(
            "INSERT INTO users (id, name, roles, service, grants, disabled,"
            " ui_sign_in) VALUES ('usr', 'u', '[]', '[]', '[]', 0, 1)"
        )
    revisions.REVISIONS.upgrade(conn, 30)
    assert _source(conn) == "configuration"
    with conn.begin():
        assert conn.exec_driver_sql("SELECT COUNT(*) FROM settings").scalar() == 0


def test_schema_31_adds_the_sealed_settings_and_keeps_the_settings(
    conn: sa.Connection,
) -> None:
    revisions.REVISIONS.upgrade(conn, 30)
    with conn.begin():
        conn.exec_driver_sql(
            "INSERT INTO settings (id, value, origin, changed_at)"
            " VALUES ('connect_loopback', 'true', 'changed', '2026-12-20')"
        )
    revisions.REVISIONS.upgrade(conn, 31)
    with conn.begin():
        kept = conn.exec_driver_sql("SELECT id, value FROM settings").all()
        sealed = conn.exec_driver_sql("SELECT COUNT(*) FROM sealed_settings")
        assert sealed.scalar() == 0
    assert [tuple(row) for row in kept] == [("connect_loopback", "true")]


def test_schema_32_gives_every_user_an_empty_list_of_addresses(
    conn: sa.Connection,
) -> None:
    revisions.REVISIONS.upgrade(conn, 31)
    with conn.begin():
        conn.exec_driver_sql(
            "INSERT INTO users (id, name, roles, service, grants, disabled,"
            " ui_sign_in) VALUES ('usr', 'u', '[]', '[]', '[]', 0, 1)"
        )
    revisions.REVISIONS.upgrade(conn, 32)
    with conn.begin():
        kept = conn.exec_driver_sql("SELECT id, name, attach_urls FROM users").all()
    assert [tuple(row) for row in kept] == [("usr", "u", "[]")]


def test_schema_33_gives_every_user_no_description(conn: sa.Connection) -> None:
    revisions.REVISIONS.upgrade(conn, 32)
    with conn.begin():
        conn.exec_driver_sql(
            "INSERT INTO users (id, name, roles, service, grants, disabled,"
            " ui_sign_in, attach_urls) VALUES ('usr', 'u', '[]', '[]', '[]', 0, 1,"
            " '[\"https://files.example.org/\"]')"
        )
    revisions.REVISIONS.upgrade(conn, 33)
    with conn.begin():
        kept = conn.exec_driver_sql(
            "SELECT id, name, attach_urls, description FROM users"
        ).all()
    assert [tuple(row) for row in kept] == [
        ("usr", "u", '["https://files.example.org/"]', None)
    ]


def _headers(conn: sa.Connection) -> list[tuple[str, str]]:
    with conn.begin():
        rows = conn.exec_driver_sql(
            "SELECT id, header FROM message_index UNION ALL"
            " SELECT thread_id, header FROM thread_links ORDER BY 1"
        ).all()
    return [(row[0], row[1]) for row in rows]


def test_schema_34_keeps_the_digest_of_a_header_no_server_takes(
    conn: sa.Connection,
) -> None:
    long, with_nul = f"<{'a1' * 2000}@x.example>", "<a\x00b@x.example>"
    # The longest a header may be, and one more.
    plain, beyond = f"<{'x' * 898}>", f"<{'x' * 899}>"
    revisions.REVISIONS.upgrade(conn, 33)
    with conn.begin():
        conn.exec_driver_sql(
            "INSERT INTO accounts (id, email, provider, status)"
            " VALUES ('acc', 'me@example.org', 'imap', 'connected')"
        )
        for number, header in enumerate((long, with_nul, plain, None, beyond)):
            conn.exec_driver_sql(
                "INSERT INTO message_index (account_id, id, native_id, folder_id,"
                " header) VALUES ('acc', ?, ?, 'inbox', ?)",
                (f"msg_{number}", f"native_{number}", header),
            )
            if header is not None:
                conn.exec_driver_sql(
                    "INSERT INTO thread_links (account_id, header, thread_id)"
                    " VALUES ('acc', ?, ?)",
                    (header, f"thr_{number}"),
                )
    revisions.REVISIONS.upgrade(conn, 34)
    first, second = indexed(long), indexed(with_nul)
    after = _headers(conn)
    # What the sync writes from now on, so a thread is found by either.
    assert after == [
        ("msg_0", first),
        ("msg_1", second),
        ("msg_2", plain),
        ("msg_3", None),
        ("msg_4", indexed(beyond)),
        ("thr_0", first),
        ("thr_1", second),
        ("thr_2", plain),
        ("thr_4", indexed(beyond)),
    ]
    # Run once more, it finds nothing to change.
    with conn.begin():
        conn.exec_driver_sql("UPDATE alembic_version SET version_num = '0033'")
    revisions.REVISIONS.upgrade(conn, 34)
    assert _headers(conn) == after


def _typed(conn: sa.Connection) -> list[tuple[str, str | None, str]]:
    """What the records of the audit hold of a caller's typing."""
    with conn.begin():
        rows = conn.exec_driver_sql(
            "SELECT user_name, record, detail FROM activity ORDER BY id"
        ).all()
    return [(row[0], row[1], row[2]) for row in rows]


def test_schema_35_writes_a_nul_in_the_audit_as_its_escape(
    conn: sa.Connection,
) -> None:
    typed: list[tuple[str, str | None, str]] = [
        ("Anna", "a\x00b", "could not connect a\x00b\x00 (imap): no\naddress"),
        ("An\x00na", "\x00" * 200, "\x00" * 8000),
        ("Bea", None, "read the service log\n"),
    ]
    revisions.REVISIONS.upgrade(conn, 34)
    with conn.begin():
        for number, held in enumerate(typed):
            conn.exec_driver_sql(
                "INSERT INTO activity (id, at, activity, outcome, user_name, record,"
                " detail) VALUES (?, '2026-12-01T00:00:00Z', 'a.b', 'done', ?, ?, ?)",
                (f"evt_{number}", *held),
            )
    revisions.REVISIONS.upgrade(conn, 35)
    after = _typed(conn)
    # What the audit writes from now on, but for the breaks of a line: a
    # server takes them, so they stay.
    assert after == [
        ("Anna", r"a\x00b", "could not connect a\\x00b\\x00 (imap): no\naddress"),
        (
            r"An\x00na",
            shown_text.cut(text.escaped("\x00" * 200), LONGEST_RECORD),
            shown_text.cut(text.escaped("\x00" * 8000), LONGEST_DETAIL),
        ),
        ("Bea", None, "read the service log\n"),
    ]
    # Run once more, it finds nothing to change.
    with conn.begin():
        conn.exec_driver_sql("UPDATE alembic_version SET version_num = '0034'")
    revisions.REVISIONS.upgrade(conn, 35)
    assert _typed(conn) == after


def test_the_schemas_after_28_keep_a_user_and_what_refers_to_it(
    conn: sa.Connection,
) -> None:
    """With the references held, as the service holds them."""
    driver: sqlite3.Connection = driver_of(conn)
    # Before any transaction: inside one the pragma does nothing.
    driver.execute("PRAGMA foreign_keys = ON")
    assert driver.execute("PRAGMA foreign_keys").fetchone() == (1,)
    assert users_kept_from_28(conn) == USERS_KEPT


def test_a_new_database_is_made_by_the_revisions(tmp_path: Path) -> None:
    db = Database(tmp_path / "new.db")
    assert db.migrated is not None
    assert (db.migrated.before, db.migrated.after) == (0, revisions.SCHEMA_VERSION)
    assert db.schema_version() == revisions.SCHEMA_VERSION
    db.close()


def test_a_database_whose_two_numbers_disagree_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "torn.db"
    db = Database(path)
    run(db, "UPDATE alembic_version SET version_num = '0025'")
    db.close()
    newest = revisions.SCHEMA_VERSION
    with pytest.raises(
        StorageError, match=f"says schema {newest} and its revisions 25"
    ):
        Database(path)


# What each revision of a release runs, as a hash of its module: a
# database of that release has run it, so it is never changed. A release
# adds its own. The base in revision.py is not part of it: a change
# there that changes what a released step does is a new revision, never
# an edit.
RELEASED_REVISIONS: dict[int, str] = {
    # 0.12.0
    26: "ab7644a64afb9cf0f522fd6f0cecb03993525dc72ffbc3dbd72cae9c7e669983",
    # 0.16.0
    27: "53c347b1aadbb549345435f9956444d06194bf9da1c5659815174974ce1c36fd",
    # 0.18.0
    28: "5d002fb93dee6ec5ec72da73b8cc4c7ea63ca5b4dada636e9bb7cbeb3345b354",
    # 0.19.0
    29: "e5412ae1d2c804e426ff9b7ac9ab19307e6100d9ab60e7a251cfa391ce527b61",
    # 0.20.0
    30: "b7c6226e1337922f438a07f32bece547fc07f6c4c5c6c7d9331c605fea1760b0",
    31: "89c14d2028e09573d9bb74bd557cc0e3ea55b559645372f94d7cc2a8a0e163ee",
    32: "2b284a0b497282f83c1352de7d7458b475fc204f844c5d566f3601bc5fcbede1",
    33: "92c7f30546310fdea61dbd4f669d573f85d69bb2374f2368c0365f6ac0f59675",
    34: "346f47f42c90eec17399dc2e4364bd827ad84fcbd5b71c54fc86081905570ee7",
    35: "e28c2c8360389500591aef2e4a58db068b2dc6ea766a10043ea40ebd6e647cf4",
}


def _module(number: int) -> Path:
    [path] = revisions.VERSIONS.glob(f"r{number:04d}_*.py")
    return path


def fingerprint(number: int) -> str:
    return hashlib.sha256(
        _module(number).read_bytes().replace(b"\r\n", b"\n")
    ).hexdigest()


def test_a_released_revision_is_never_changed() -> None:
    changed = [
        number
        for number, digest in sorted(RELEASED_REVISIONS.items())
        if fingerprint(number) != digest
    ]
    assert changed == [], "shipped in a release: make a new revision instead"


def test_every_revision_is_a_class_named_after_its_number() -> None:
    for number in revisions.REVISIONS.numbers():
        path = _module(number)
        assert re.fullmatch(rf"r{number:04d}_\w+\.py", path.name), path.name
        spec = importlib.util.spec_from_file_location(path.stem, path)
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        [step] = [
            v
            for v in vars(module).values()
            if isinstance(v, type)
            and issubclass(v, revisions.Revision)
            and v is not revisions.Revision
        ]
        assert step.version == number, path.name
        assert step.__name__.startswith(f"R{number:04d}"), path.name
        assert module.revision == revision.name_of(number), path.name
