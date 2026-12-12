"""The messages of the state file narrowed for a list: by state, by a
keyword the agent recorded, by none, by the label of the newest decision
and by who made it, a page at a time from a position, and the neighbours
of one message in that order. Read for the result list of an instance in
the cockpit and the page of a message."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal

import sqlalchemy as sa

from .messages import MessageRow, _message_row, _select
from .rows import _Rows, _text
from .schema import actions, messages, steps

_m, _s, _a = messages.c, steps.c, actions.c
# The text of a result read as JSON, as store/days.py reads it.
_JSON = sa.JSON().with_variant(sa.Text(), "sqlite")
# The action that records a keyword, its argument the keyword.
_KEYWORD = "add_keyword"
# The states of a message that has a decision to act on.
_DECIDED = ("decided", "done")


@dataclass(frozen=True, slots=True)
class Position:
    """Where a page ended: the row after which the next page starts."""

    created: datetime
    account_id: str
    message_id: str


@dataclass(frozen=True, slots=True)
class Narrowed:
    """What a list of messages is narrowed by. Every condition given
    holds together. ``keyword`` is a keyword recorded for the message,
    carried out or not, ``no_keyword`` a message decided without one,
    ``label`` and ``source`` those of its newest decision. ``before`` is
    the position a page starts after."""

    state: str | None = None
    keyword: str | None = None
    no_keyword: bool = False
    label: str | None = None
    source: Literal["baseline", "model"] | None = None
    before: Position | None = None


def _keyword(argument: str | None = None) -> sa.Exists:
    """Whether a keyword, or this one, is recorded for the message."""
    found = sa.exists().where(
        _a.account_id == _m.account_id,
        _a.message_id == _m.message_id,
        _a.action == _KEYWORD,
    )
    return found.where(_a.argument == argument) if argument is not None else found


def _latest() -> sa.Subquery:
    """The id of the newest decision of each message."""
    return (
        sa.select(_s.account_id, _s.message_id, sa.func.max(_s.id).label("id"))
        .where(_s.step == "decision")
        .group_by(_s.account_id, _s.message_id)
        .subquery("latest")
    )


def _narrowed(query: sa.Select[Any], narrowed: Narrowed) -> sa.Select[Any]:
    """``query`` over the messages with the conditions of ``narrowed``,
    its position left out."""
    if narrowed.state is not None:
        query = query.where(_m.state == narrowed.state)
    if narrowed.keyword is not None:
        query = query.where(_keyword(narrowed.keyword))
    if narrowed.no_keyword:
        query = query.where(_m.state.in_(_DECIDED), ~_keyword())
    if narrowed.label is None and narrowed.source is None:
        return query
    latest = _latest()
    decision = steps.alias("decision")
    result = sa.cast(decision.c.result, _JSON)
    query = query.join(
        latest,
        sa.and_(
            latest.c.account_id == _m.account_id,
            latest.c.message_id == _m.message_id,
        ),
    ).join(decision, decision.c.id == latest.c.id)
    if narrowed.label is not None:
        query = query.where(result["label"].as_string() == narrowed.label)
    if narrowed.source is not None:
        query = query.where(result["source"].as_string() == narrowed.source)
    return query


def _after(position: Position) -> sa.ColumnElement[bool]:
    """The rows that come after ``position`` in the order of a list:
    ``created``, ``account_id`` and ``message_id``, all descending."""
    created = _text(position.created)
    return sa.or_(
        _m.created < created,
        sa.and_(
            _m.created == created,
            sa.or_(
                _m.account_id < position.account_id,
                sa.and_(
                    _m.account_id == position.account_id,
                    _m.message_id < position.message_id,
                ),
            ),
        ),
    )


def _before(position: Position) -> sa.ColumnElement[bool]:
    """The rows that come before ``position`` in the order of a list, the
    mirror of :func:`_after`."""
    created = _text(position.created)
    return sa.or_(
        _m.created > created,
        sa.and_(
            _m.created == created,
            sa.or_(
                _m.account_id > position.account_id,
                sa.and_(
                    _m.account_id == position.account_id,
                    _m.message_id > position.message_id,
                ),
            ),
        ),
    )


class _Listing(_Rows):
    """The messages narrowed for a list, and the choices to narrow by."""

    def listed(self, narrowed: Narrowed, limit: int) -> list[MessageRow]:
        """The newest ``limit`` messages that match ``narrowed``, after its
        position when it has one."""
        query = _narrowed(_select().select_from(messages), narrowed)
        if narrowed.before is not None:
            query = query.where(_after(narrowed.before))
        query = query.order_by(
            _m.created.desc(), _m.account_id.desc(), _m.message_id.desc()
        ).limit(limit)
        with self._conn() as conn:
            return [_message_row(row) for row in conn.execute(query)]

    def newer(self, narrowed: Narrowed, position: Position) -> MessageRow | None:
        """The message that matches ``narrowed`` and comes right before
        ``position`` in the order of a list, none for the newest. The row
        right after it is ``listed`` with ``position`` as ``before``."""
        query = (
            _narrowed(_select().select_from(messages), narrowed)
            .where(_before(position))
            .order_by(_m.created, _m.account_id, _m.message_id)
            .limit(1)
        )
        with self._conn() as conn:
            row = conn.execute(query).first()
        return None if row is None else _message_row(row)

    def matching(self, narrowed: Narrowed) -> int:
        """How many messages match ``narrowed``, its position left out."""
        query = _narrowed(sa.select(sa.func.count()).select_from(messages), narrowed)
        with self._conn() as conn:
            return int(conn.execute(query).scalar_one())

    def keyword_counts(self) -> dict[str, int]:
        """Each keyword recorded, carried out or not, with the number of
        messages it was recorded for, sorted by the keyword."""
        pairs = (
            sa.select(_a.account_id, _a.message_id, _a.argument)
            .where(_a.action == _KEYWORD)
            .distinct()
            .subquery("pairs")
        )
        query = (
            sa.select(pairs.c.argument, sa.func.count())
            .group_by(pairs.c.argument)
            .order_by(pairs.c.argument)
        )
        with self._conn() as conn:
            return {str(name): int(count) for name, count in conn.execute(query)}

    def label_counts(self) -> dict[str, int]:
        """Each label of a newest decision, with the number of messages
        whose newest decision names it, sorted by the label."""
        latest = _latest()
        decision = steps.alias("decision")
        label = sa.cast(decision.c.result, _JSON)["label"].as_string().label("label")
        query = (
            sa.select(label, sa.func.count())
            .select_from(latest.join(decision, decision.c.id == latest.c.id))
            .group_by(label)
            .order_by(label)
        )
        with self._conn() as conn:
            return {
                str(name): int(count)
                for name, count in conn.execute(query)
                if name is not None
            }
