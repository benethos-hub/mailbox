"""The tables as SQLAlchemy describes them: the same schema as the one the
old steps make and the one the baseline of the revisions makes, and right
for PostgreSQL from the start."""

from __future__ import annotations

import sqlite3
from contextlib import closing
from pathlib import Path

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql
from sqlalchemy.schema import CreateTable

from benethos_mailbox_common.storage.file_place import sqlite_engine
from benethos_mailbox_common.storage.tables import BOOKKEEPING
from benethos_mailbox_service.data.storage import Database
from benethos_mailbox_service.data.storage.sql import revisions
from benethos_mailbox_service.data.storage.sql.schema import METADATA, _sealed

from ...schema_helpers import at_schema, shape


def _shape(path: Path) -> dict[str, object]:
    with closing(sqlite3.connect(path)) as conn:
        found = shape(conn)
    return {name: table for name, table in found.items() if name not in BOOKKEEPING}


def _meta(path: Path) -> list[tuple[str, str]]:
    with closing(sqlite3.connect(path)) as conn:
        return sorted(conn.execute("SELECT key, value FROM meta"))


def _alike(made: dict[str, object], other: dict[str, object]) -> None:
    assert sorted(made) == sorted(other)
    for table in other:
        assert made[table] == other[table], table


def test_the_baseline_is_the_schema_the_old_steps_end_at(tmp_path: Path) -> None:
    driver = sqlite3.connect(tmp_path / "baseline.db", isolation_level=None)
    engine = sqlite_engine(lambda: driver)
    with engine.connect() as conn:
        revisions.REVISIONS.upgrade(conn, revisions.BASELINE)
    engine.dispose()
    driver.close()
    at_schema(tmp_path / "old.db", revisions.BASELINE).close()
    _alike(_shape(tmp_path / "baseline.db"), _shape(tmp_path / "old.db"))
    assert _meta(tmp_path / "baseline.db") == _meta(tmp_path / "old.db")


def test_the_definitions_are_the_schema_of_the_last_revision(tmp_path: Path) -> None:
    Database(tmp_path / "revised.db").close()
    engine = sa.create_engine(f"sqlite:///{tmp_path / 'described.db'}")
    METADATA.create_all(engine)
    engine.dispose()
    _alike(_shape(tmp_path / "described.db"), _shape(tmp_path / "revised.db"))


def test_on_postgresql_text_compares_byte_for_byte() -> None:
    dialect = postgresql.dialect()
    for table in METADATA.sorted_tables:
        made = str(CreateTable(table).compile(dialect=dialect))
        assert "BLOB" not in made, table.name
        for column in table.columns:
            if isinstance(column.type, sa.Text):
                assert f'{column.name} TEXT COLLATE "C"' in made, column


def test_the_one_default_that_is_not_a_fixed_value() -> None:
    computed = [
        f"{table.name}.{column.name}"
        for table in METADATA.sorted_tables
        for column in table.columns
        if column.server_default is not None
        and isinstance(column.server_default.arg, sa.sql.functions.FunctionElement)
    ]
    assert computed == ["keys.created_at"]


# The keys of text the first schema made without NOT NULL. They stay so.
NULLABLE_KEYS = {
    *("accounts.id", "activity.id", "attachment_links.id", "keys.key_id"),
    *("meta.key", "outbox.id", "passkeys.id", "passwords.user_id"),
    *("roles.id", "sends.id", "tokens.id", "totp_devices.id"),
    *("users.id", "webhooks.id"),
}


def test_a_key_that_may_be_empty_is_one_of_the_first_schema() -> None:
    found = {
        f"{table.name}.{column.name}"
        for table in METADATA.sorted_tables
        for column in table.primary_key.columns
        if column.nullable and column is not table.autoincrement_column
    }
    assert found == NULLABLE_KEYS, (
        "a key of a new table is NOT NULL: make it with _new_key in "
        f"schema.py, not with _key ({sorted(found ^ NULLABLE_KEYS)})"
    )


# The unique constraints and references of today without a name in the
# definitions. They stay so.
UNNAMED = {
    *("unique message_index(account_id,id)", "unique passkeys(credential_id)"),
    *("unique message_index(account_id,native_id)", "unique tokens(token_hash)"),
    *("unique thread_links(account_id,header)", "unique attachment_links(secret_hash)"),
    *("reference attachment_links(account_id)", "reference attachment_links(token_id)"),
    *("reference attachment_links(user_id)", "reference changes(account_id)"),
    *("reference credentials(account_id)", "reference credentials(key_id)"),
    *("reference folder_states(account_id)", "reference idempotency(account_id)"),
    *("reference message_index(account_id)", "reference outbox(account_id)"),
    *("reference passkeys(user_id)", "reference passwords(user_id)"),
    *("reference recovery_codes(user_id)", "reference thread_links(account_id)"),
    *("reference tokens(user_id)", "reference totp_devices(user_id)"),
    *("reference webhook_attempts(webhook_id)", "reference webhooks(key_id)"),
}


def test_a_constraint_without_a_name_is_one_of_today() -> None:
    kinds = {sa.UniqueConstraint: "unique", sa.ForeignKeyConstraint: "reference"}
    found = {
        f"{kinds[type(constraint)]} {table.name}"
        f"({','.join(column.name for column in constraint.columns)})"
        for table in METADATA.sorted_tables
        for constraint in table.constraints
        if type(constraint) in kinds and constraint.name is None
    }
    assert found == UNNAMED, (
        "a constraint of a new table has the name PostgreSQL would give it, "
        "in the definition and in the revision: <table>_<column>_fkey for a "
        "reference, <table>_<columns joined by _>_key for a unique one "
        f"({sorted(found ^ UNNAMED)})"
    )


def test_a_sealed_value_is_its_key_nonce_and_ciphertext() -> None:
    key, nonce, ciphertext = _sealed()
    assert [key.name, nonce.name, ciphertext.name] == ["key_id", "nonce", "ciphertext"]
    [reference] = key.foreign_keys
    assert reference.target_fullname == "keys.key_id"
    assert reference.ondelete is None
    assert not (key.nullable or nonce.nullable or ciphertext.nullable)
