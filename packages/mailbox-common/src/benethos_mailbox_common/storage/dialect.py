"""How SQL differs between SQLite and PostgreSQL: the types of the
columns, and where the two write differently. The one module of the
group that names a database in its SQL. How each database is reached
lies with its place: ``file_place`` and ``sqlite_file`` for SQLite,
``server_place`` and ``server_engine`` for PostgreSQL. Everything else
speaks SQLAlchemy Core alone.

Text is compared byte for byte on both: SQLite does so, and PostgreSQL
is told so by the collation ``C``. Times are compared as ISO text and
ids sorted, which must come out the same on both.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from typing import Any, TypeVar

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql, sqlite

T = TypeVar("T")
# An INSERT that knows what to do about a row already there.
Insert = sqlite.Insert | postgresql.Insert

POSTGRESQL = "postgresql"
SQLITE = "sqlite"

# TEXT, on PostgreSQL TEXT COLLATE "C".
TEXT = sa.Text().with_variant(sa.Text(collation="C"), POSTGRESQL)
# INTEGER, on PostgreSQL BIGINT.
NUMBER = sa.Integer().with_variant(sa.BigInteger(), POSTGRESQL)
# BLOB, on PostgreSQL BYTEA.
BYTES = sa.LargeBinary()
# The key that counts up: INTEGER PRIMARY KEY AUTOINCREMENT on SQLite,
# which needs the table to say COUNTED, a column that counts itself on
# PostgreSQL.
_COUNTER = sa.BigInteger().with_variant(sa.Integer(), SQLITE)
COUNTED: dict[str, Any] = {"sqlite_autoincrement": True}


def counter(name: str) -> sa.Column[int]:
    """The key ``name`` that counts up and never hands out a number twice.
    Its table says ``**COUNTED``."""
    # SQLite keeps an INTEGER PRIMARY KEY without NOT NULL, as it is in
    # the schema the migrations made.
    return sa.Column(
        name, _COUNTER, primary_key=True, autoincrement=True, nullable=True
    )


# Stays below the parameters one statement of SQLite takes: 32,766 in
# this one, 999 in older ones.
IN_CHUNK = 500


def insert_or_update(
    table: sa.Table,
    key: Sequence[str],
    update: Sequence[str] | None,
    dialect: sa.Dialect,
) -> Insert:
    """INSERT that, where a row of the same ``key`` is there, sets its
    columns ``update`` to the new values instead. ``None``: every column
    outside the key."""
    columns = (
        [c.name for c in table.columns if c.name not in key]
        if update is None
        else list(update)
    )
    return insert_or_set(
        table,
        key,
        lambda excluded: {name: excluded[name] for name in columns},
        dialect,
    )


def insert_or_set(
    table: sa.Table,
    key: Sequence[str],
    values: Callable[[Any], Mapping[str, Any]],
    dialect: sa.Dialect,
    *,
    where: sa.ColumnElement[bool] | None = None,
) -> Insert:
    """INSERT that, where a row of the same ``key`` is there, sets what
    ``values`` makes of the row the INSERT would have added instead: its
    columns are those of the argument, ``excluded`` in both databases.
    ``where``: only a row there that holds to it is set, else none."""
    statement = _upsert(table, dialect)
    return statement.on_conflict_do_update(
        index_elements=list(key), set_=dict(values(statement.excluded)), where=where
    )


def insert_or_skip(table: sa.Table, dialect: sa.Dialect) -> Insert:
    """INSERT that leaves out a row that would break any condition of
    being unique, and goes on."""
    return _upsert(table, dialect).on_conflict_do_nothing()


def greater(
    first: sa.ColumnElement[Any], second: sa.ColumnElement[Any], dialect: sa.Dialect
) -> sa.ColumnElement[Any]:
    """The greater of two values: MAX(a, b) on SQLite, GREATEST(a, b) on
    PostgreSQL."""
    if dialect.name == SQLITE:
        return sa.func.max(first, second)
    return sa.func.greatest(first, second)


def storable(value: str) -> bool:
    """Whether a row may hold ``value``, so whether a question about it is
    worth asking. Not with a NUL, which PostgreSQL takes in no text, nor
    where it cannot be written as UTF-8, such as half a surrogate pair of
    a JSON body: the drivers refuse the whole question for either."""
    try:
        return b"\x00" not in value.encode("utf-8")
    except UnicodeEncodeError:
        return False


def in_chunks(values: Iterable[T]) -> Iterator[list[T]]:
    """The distinct ``values`` in their order, in chunks small enough for
    one ``IN``. A text that is not ``storable`` is left out: no row holds
    it."""
    unique = [
        value
        for value in dict.fromkeys(values)
        if not isinstance(value, str) or storable(value)
    ]
    for start in range(0, len(unique), IN_CHUNK):
        yield unique[start : start + IN_CHUNK]


def begin_at_once(connection: sa.Connection) -> None:
    """How a transaction begins. On SQLite at once as a writer, so two
    transactions never meet halfway: the one place of the group that
    hands the driver a statement as text."""
    if connection.dialect.name == SQLITE:
        connection.exec_driver_sql("BEGIN IMMEDIATE")


# Where SQLite keeps the last number a counting key handed out.
_SEQUENCE = sa.table("sqlite_sequence", sa.column("name"), sa.column("seq"))


def count_on_from(connection: sa.Connection, table: sa.Table, last: int) -> None:
    """The counting key of ``table`` hands out numbers after ``last`` at
    least, also when the rows that had them are gone. Never lowered. On
    SQLite in ``sqlite_sequence``, on PostgreSQL in the sequence of the
    column."""
    if connection.dialect.name == POSTGRESQL:
        _sequence_on_from(connection, table, last)
        return
    name = _SEQUENCE.c.name == table.name
    raised = connection.execute(
        sa.update(_SEQUENCE).where(name).values(seq=sa.func.max(_SEQUENCE.c.seq, last))
    ).rowcount
    if not raised:
        connection.execute(sa.insert(_SEQUENCE).values(name=table.name, seq=last))


def _sequence_on_from(connection: sa.Connection, table: sa.Table, last: int) -> None:
    """The sequence behind the counting key of ``table``, set to ``last``
    when it would hand out that number or a lower one."""
    [key] = table.primary_key.columns
    found = connection.execute(
        sa.select(sa.func.pg_get_serial_sequence(table.name, key.name))
    ).scalar()
    if found is None:
        raise ValueError(f"the key of {table.name} counts with no sequence")
    schema, _, name = str(found).partition(".")
    sequence = sa.table(
        name, sa.column("last_value"), sa.column("is_called"), schema=schema
    )
    held = connection.execute(
        sa.select(sequence.c.last_value, sequence.c.is_called)
    ).one()
    current = held.last_value if held.is_called else 0
    if last > current:
        connection.execute(sa.select(sa.func.setval(str(found), last)))


def _upsert(table: sa.Table, dialect: sa.Dialect) -> Insert:
    if dialect.name == POSTGRESQL:
        return postgresql.insert(table)
    return sqlite.insert(table)


def reading_fixed(connection: sa.Connection) -> sa.Connection:
    """``connection`` reading one state in each transaction, writing
    nothing: REPEATABLE READ, on PostgreSQL read only as well."""
    options: dict[str, Any] = {"isolation_level": "REPEATABLE READ"}
    if connection.dialect.name == POSTGRESQL:
        options["postgresql_readonly"] = True
    return connection.execution_options(**options)
