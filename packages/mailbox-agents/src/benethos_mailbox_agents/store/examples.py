"""The examples of the state file: decisions of the model a later mail is
compared with, docs/mailbox-agents/concept/state.md.

A vector is stored as text, the base64 of its numbers as little-endian
32-bit floats. It is derived from the text of a mail and treated as that
text: it goes with its message, and a deletion shrinks the file so the
deleted rows are overwritten. In memory it is held as it is stored, an
array of 32-bit floats, a quarter of the size of a tuple of them.
"""

from __future__ import annotations

import base64
import struct
import sys
from array import array
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime

import sqlalchemy as sa

from ..records import MessageRef
from .rows import _named, _Rows, _text, _time
from .schema import examples

_e = examples.c


@dataclass(frozen=True, slots=True)
class Example:
    """A category the model chose for a message in a space, with the
    vector of the text it read, held as it is stored. The vector is left
    out of the repr."""

    ref: MessageRef
    thread_id: str | None
    space: str
    model: str
    value: str
    vector: Sequence[float] = field(repr=False)
    at: datetime

    def __post_init__(self) -> None:
        object.__setattr__(self, "vector", _floats(self.vector))


def _floats(vector: Sequence[float]) -> array[float]:
    """``vector`` as 32-bit floats."""
    if isinstance(vector, array) and vector.typecode == "f":
        return vector
    return array("f", vector)


def pack(vector: Sequence[float]) -> str:
    """A vector as it is stored."""
    return base64.b64encode(struct.pack(f"<{len(vector)}f", *vector)).decode("ascii")


def unpack(text: str) -> array[float]:
    """A vector as it was stored."""
    found = array("f", base64.b64decode(text))
    if sys.byteorder == "big":
        found.byteswap()
    return found


def _example(row: sa.Row[tuple[object, ...]]) -> Example:
    return Example(
        ref=MessageRef(account_id=row.account_id, message_id=row.message_id),
        thread_id=row.thread_id,
        space=row.space,
        model=row.model,
        value=row.value,
        vector=unpack(row.vector),
        at=_time(row.at),
    )


class _Examples(_Rows):
    """The examples of an agent, per space and embedding model."""

    def add_example(self, example: Example) -> None:
        """Keep ``example``, in place of one of the same message and space."""
        ref = example.ref
        with self._conn() as conn:
            conn.execute(
                sa.delete(examples).where(
                    _e.account_id == ref.account_id,
                    _e.message_id == ref.message_id,
                    _e.space == example.space,
                )
            )
            conn.execute(
                sa.insert(examples).values(
                    account_id=ref.account_id,
                    message_id=ref.message_id,
                    thread_id=example.thread_id,
                    space=example.space,
                    model=example.model,
                    value=example.value,
                    vector=pack(example.vector),
                    at=_text(example.at),
                )
            )

    def examples(self, space: str, model: str) -> list[Example]:
        """The examples of ``space`` under the embedding model ``model``,
        oldest first."""
        query = (
            sa.select(examples)
            .where(_e.space == space, _e.model == model)
            .order_by(_e.at, _e.id)
        )
        with self._conn() as conn:
            return [_example(row) for row in conn.execute(query)]

    def examples_elsewhere(self, space: str, model: str) -> list[Example]:
        """The examples of ``space`` under another embedding model than
        ``model``, oldest first: those to embed anew."""
        query = (
            sa.select(examples)
            .where(_e.space == space, _e.model != model)
            .order_by(_e.at, _e.id)
        )
        with self._conn() as conn:
            return [_example(row) for row in conn.execute(query)]

    def example_refs(self, space: str) -> set[MessageRef]:
        """The messages with an example of ``space``, under any embedding
        model."""
        query = sa.select(_e.account_id, _e.message_id).where(_e.space == space)
        with self._conn() as conn:
            return {
                MessageRef(account_id=account_id, message_id=message_id)
                for account_id, message_id in conn.execute(query)
            }

    def delete_examples(self, ref: MessageRef) -> int:
        """Delete the examples of a message, in every space. Answers how
        many."""
        return self._deleted(
            sa.delete(examples).where(
                _e.account_id == ref.account_id, _e.message_id == ref.message_id
            )
        )

    def purge_examples(self, before: datetime) -> int:
        """Delete the examples older than ``before``. Answers how many."""
        with _named(self._name):
            return self._db.purge(examples, "at", before)

    def keep_newest_examples(self, space: str, count: int) -> int:
        """Delete all but the newest ``count`` examples of ``space``.
        Answers how many went."""
        newest = (
            sa.select(_e.id)
            .where(_e.space == space)
            .order_by(_e.at.desc(), _e.id.desc())
            .limit(count)
            .scalar_subquery()
        )
        return self._deleted(
            sa.delete(examples).where(_e.space == space, _e.id.not_in(newest))
        )

    def example_spaces(self) -> list[str]:
        """The spaces that hold examples."""
        query = sa.select(_e.space).distinct().order_by(_e.space)
        with self._conn() as conn:
            return [str(space) for (space,) in conn.execute(query)]

    def count_examples(self, space: str | None = None) -> int:
        """How many examples there are, of ``space`` or of all."""
        query = sa.select(sa.func.count()).select_from(examples)
        if space is not None:
            query = query.where(_e.space == space)
        with self._conn() as conn:
            return int(conn.execute(query).scalar_one())

    def _deleted(self, statement: sa.Delete) -> int:
        """Run a deletion, and shrink the file after one that removed
        rows. Answers how many."""
        with self._conn() as conn:
            removed = int(conn.execute(statement).rowcount)
        if removed:
            with _named(self._name):
                self._db.shrink()
        return removed
