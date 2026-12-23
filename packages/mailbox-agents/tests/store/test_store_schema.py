"""The schema of the state file three ways alike: as the baseline revision
makes a new file, as the old steps bring an old file to it, and as
``store/schema.py`` defines it. And a file of each old schema keeps its
rows on the way."""

from __future__ import annotations

import inspect
import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
import sqlalchemy as sa

from benethos_mailbox_agents.records import MessageRef, StepResult
from benethos_mailbox_agents.store import MIGRATIONS, SCHEMA_VERSION, Store
from benethos_mailbox_agents.store.revisions import BASELINE, REVISIONS
from benethos_mailbox_agents.store.schema import METADATA

NOW = datetime(2026, 11, 27, 9, 0, tzinfo=UTC)
REF = MessageRef(account_id="acc", message_id="m1")


def _shape(path: Path) -> dict[str, Any]:
    """Per table its columns (name, type, NOT NULL, default, place in the
    key) and its indexes with their columns, the bookkeeping of the
    revisions left out."""
    with closing(sqlite3.connect(path)) as db:
        tables = [
            row[0]
            for row in db.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table' "
                "AND name NOT LIKE 'sqlite_%' AND name != 'alembic_version'"
            )
        ]
        return {
            name: (
                [tuple(r[1:]) for r in db.execute(f"PRAGMA table_info({name})")],
                sorted(
                    (
                        index[1],
                        [c[2] for c in db.execute(f"PRAGMA index_info({index[1]})")],
                    )
                    for index in db.execute(f"PRAGMA index_list({name})")
                    if not index[1].startswith("sqlite_autoindex")
                ),
            )
            for name in sorted(tables)
        }


def _old_steps(path: Path, upto: int) -> None:
    with closing(sqlite3.connect(path)) as raw, raw:
        for number in range(1, upto + 1):
            for statement in MIGRATIONS.step(number).statements:
                raw.execute(inspect.cleandoc(statement))
        raw.execute(f"PRAGMA user_version = {upto}")


def test_the_baseline_the_old_steps_and_the_definitions_agree(tmp_path: Path) -> None:
    """A new file, one the old steps made and the revisions after them
    brought forward, and the definitions: one shape."""
    Store.open(tmp_path / "new.db").close()
    _old_steps(tmp_path / "old.db", MIGRATIONS.schema_version)
    Store.open(tmp_path / "old.db").close()
    engine = sa.create_engine(f"sqlite:///{(tmp_path / 'defined.db').as_posix()}")
    METADATA.create_all(engine)
    engine.dispose()

    made = _shape(tmp_path / "new.db")

    assert made == _shape(tmp_path / "old.db")
    assert made == _shape(tmp_path / "defined.db")
    assert MIGRATIONS.schema_version == BASELINE
    assert SCHEMA_VERSION > BASELINE


def test_a_file_of_schema_5_keeps_its_actions(tmp_path: Path) -> None:
    """Schema 6 adds what an action made and how a send ended: a row of
    before keeps its values and has neither."""
    path = tmp_path / "forwarding.db"
    _old_steps(path, BASELINE)
    at = NOW.isoformat()
    with closing(sqlite3.connect(path)) as raw, raw:
        raw.execute(
            "INSERT INTO actions (account_id, message_id, action, argument, "
            "before, stage, executed, at) VALUES ('acc', 'm1', 'draft_forward', "
            "'inline:books@example.org', '{}', 'suggest', 1, ?)",
            (at,),
        )

    with Store.open(path) as store:
        assert store.version == SCHEMA_VERSION
        [row] = store.actions(REF)
        assert (row.action, row.executed, row.made, row.ended) == (
            "draft_forward",
            True,
            None,
            None,
        )


@pytest.mark.parametrize("schema", [1, 2, 3, 4])
def test_a_file_of_an_old_schema_keeps_its_rows(tmp_path: Path, schema: int) -> None:
    path = tmp_path / "counting.db"
    _old_steps(path, schema)
    at = NOW.isoformat()
    with closing(sqlite3.connect(path)) as raw, raw:
        raw.execute(
            "INSERT INTO messages (account_id, message_id, state, attempts, "
            "next_attempt, created, updated) VALUES ('acc', 'm1', 'done', 2, ?, ?, ?)",
            (at, at, at),
        )
        raw.execute(
            "INSERT INTO cursor (id, state, updated) VALUES (1, 'token-7', ?)", (at,)
        )

    with Store.open(path) as store:
        assert store.version == SCHEMA_VERSION
        assert store.migrated is not None
        assert (store.migrated.before, store.migrated.after) == (schema, SCHEMA_VERSION)
        row = store.message(REF)
        assert row is not None
        assert (row.state, row.attempts) == ("done", 2)
        assert store.cursor() == "token-7"

    [kept] = tmp_path.glob("counting.db.before-schema-5-*")
    with closing(sqlite3.connect(kept)) as copy:
        assert copy.execute("PRAGMA user_version").fetchone()[0] == schema
    with Store.open(path, read_only=True) as reader:
        assert reader.counts()["done"] == 1


def test_a_file_of_schema_7_keeps_its_rows_and_gets_the_examples(
    tmp_path: Path,
) -> None:
    """Schema 8 adds the table of the examples: a file of schema 7 keeps
    its messages and has none."""
    path = tmp_path / "categorization.db"
    engine = sa.create_engine(f"sqlite:///{path.as_posix()}")
    with engine.connect() as conn:
        REVISIONS.upgrade(conn, 7)
    engine.dispose()
    at = NOW.isoformat()
    with closing(sqlite3.connect(path)) as raw, raw:
        assert raw.execute(
            "SELECT value FROM meta WHERE key = 'schema_version'"
        ).fetchone() == ("7",)
        raw.execute(
            "INSERT INTO messages (account_id, message_id, state, attempts, "
            "next_attempt, created, updated) VALUES ('acc', 'm1', 'done', 1, ?, ?, ?)",
            (at, at, at),
        )

    with Store.open(path) as store:
        assert store.version == SCHEMA_VERSION
        row = store.message(REF)
        assert row is not None
        assert (row.state, row.attempts) == ("done", 1)
        assert store.count_examples() == 0


def test_a_file_of_schema_8_keeps_its_actions_with_no_reason(tmp_path: Path) -> None:
    """Schema 9 adds why an action was held: an action of a file of schema
    8 keeps its row, its reason not known, and a new one is written with
    it."""
    path = tmp_path / "categorization.db"
    engine = sa.create_engine(f"sqlite:///{path.as_posix()}")
    with engine.connect() as conn:
        REVISIONS.upgrade(conn, 8)
    engine.dispose()
    at = NOW.isoformat()
    with closing(sqlite3.connect(path)) as raw, raw:
        raw.execute(
            "INSERT INTO actions (account_id, message_id, action, argument, "
            "before, stage, executed, at) VALUES "
            "('acc', 'm1', 'add_keyword', 'agent-x', '[]', 'shadow', 0, ?)",
            (at,),
        )

    with Store.open(path) as store:
        assert store.version >= 9
        store.add_action(
            REF,
            action="add_keyword",
            argument="agent-y",
            before=[],
            stage="full",
            executed=False,
            now=NOW,
            held="sender_check",
        )
        found = store.actions(REF)

    assert [(a.argument, a.held) for a in found] == [
        ("agent-x", None),
        ("agent-y", "sender_check"),
    ]


def test_a_file_of_schema_9_keeps_its_messages_none_cut_off(tmp_path: Path) -> None:
    """Schema 10 keeps the mark of a message whose effect an upstream
    away cut off: a message of a file of schema 9 keeps its row, not cut
    off, and the mark is kept from then on."""
    path = tmp_path / "categorization.db"
    engine = sa.create_engine(f"sqlite:///{path.as_posix()}")
    with engine.connect() as conn:
        REVISIONS.upgrade(conn, 9)
    engine.dispose()
    at = NOW.isoformat()
    with closing(sqlite3.connect(path)) as raw, raw:
        raw.execute(
            "INSERT INTO messages (account_id, message_id, state, attempts, "
            "next_attempt, created, updated) VALUES "
            "('acc', 'm1', 'pending', 0, ?, ?, ?)",
            (at, at, at),
        )

    with Store.open(path) as store:
        assert store.version == SCHEMA_VERSION
        assert not store.cut_off(REF)
        store.set_cut_off(REF, True)
        assert store.cut_off(REF)
        row = store.message(REF)

    assert row is not None
    assert row.state == "pending"


def test_a_file_of_schema_10_keeps_its_rows_and_counts_on(tmp_path: Path) -> None:
    """Schema 11 sets the counting keys of a moved state on. A file of
    SQLite counts on by itself: its rows stay, and the next step takes
    the number after them."""
    path = tmp_path / "categorization.db"
    engine = sa.create_engine(f"sqlite:///{path.as_posix()}")
    with engine.connect() as conn:
        REVISIONS.upgrade(conn, 10)
    engine.dispose()
    at = NOW.isoformat()
    with closing(sqlite3.connect(path)) as raw, raw:
        raw.execute(
            "INSERT INTO messages (account_id, message_id, state, attempts, "
            "next_attempt, created, updated) VALUES "
            "('acc', 'm1', 'pending', 0, ?, ?, ?)",
            (at, at, at),
        )
        for n in (1, 2, 3):
            raw.execute(
                "INSERT INTO steps (id, account_id, message_id, step, "
                "prompt_version, model_alias, model, result, at) VALUES "
                "(?, 'acc', 'm1', 'decision', '1', 'alias', 'model', ?, ?)",
                (n, f'{{"n": {n}}}', at),
            )

    with Store.open(path) as store:
        assert store.version == SCHEMA_VERSION
        assert len(store.steps(REF)) == 3
        store.add_step(REF, StepResult(step="decision", result={"n": 4}, at=NOW), "a")
        assert [s.result for s in store.steps(REF)][-1] == {"n": 4}
    with closing(sqlite3.connect(path)) as raw:
        assert [row[0] for row in raw.execute("SELECT id FROM steps ORDER BY id")] == [
            1,
            2,
            3,
            4,
        ]


# The keys the steps of the file made without NOT NULL. They stay so.
NULLABLE_KEYS = {
    *("steps.id", "actions.id", "calls.id", "examples.id"),
    *("cursor.id", "passes.id", "profile.id", "meta.key"),
}
# The counting keys without AUTOINCREMENT on SQLite. They stay so.
PLAIN_COUNTERS = {"steps.id", "actions.id", "calls.id", "examples.id"}


def _counted(table: sa.Table) -> bool:
    return bool(table.dialect_options["sqlite"].get("autoincrement"))


def test_a_key_that_may_be_empty_is_one_of_today() -> None:
    found = {
        f"{table.name}.{column.name}"
        for table in METADATA.sorted_tables
        for column in table.primary_key.columns
        if column.nullable
        and not (_counted(table) and column is table.autoincrement_column)
    }
    assert found == NULLABLE_KEYS, (
        "a key of a new table is NOT NULL, a counting key is _counting_key in "
        f"store/schema.py ({sorted(found ^ NULLABLE_KEYS)})"
    )


def test_a_counting_key_that_may_count_again_is_one_of_today() -> None:
    found = {
        f"{table.name}.{table.autoincrement_column.name}"
        for table in METADATA.sorted_tables
        if table.autoincrement_column is not None and not _counted(table)
    }
    assert found == PLAIN_COUNTERS, (
        "the counting key of a new table is _counting_key in store/schema.py, "
        "and its table says **dialect.COUNTED "
        f"({sorted(found ^ PLAIN_COUNTERS)})"
    )


def test_a_file_of_schema_11_keeps_its_cursor(tmp_path: Path) -> None:
    """Schema 12 adds the accounts the cursor stands for: the one written
    before keeps its place and names none."""
    path = tmp_path / "counting.db"
    engine = sa.create_engine(f"sqlite:///{path.as_posix()}")
    with engine.connect() as conn:
        REVISIONS.upgrade(conn, 11)
    engine.dispose()
    with closing(sqlite3.connect(path)) as raw, raw:
        raw.execute(
            "INSERT INTO cursor (id, state, updated) VALUES (1, 'token-7', ?)",
            (NOW.isoformat(),),
        )

    with Store.open(path) as store:
        assert store.version == SCHEMA_VERSION == 12
        assert (store.cursor(), store.cursor_accounts()) == ("token-7", frozenset())
        store.set_cursor("token-8", NOW, {"acc2", "acc1"})
        assert store.cursor_accounts() == {"acc1", "acc2"}
