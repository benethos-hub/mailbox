"""The actions of the state file: what an agent asked, and whether it was done."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime
from typing import Any

import sqlalchemy as sa

from ..records import MessageRef
from .rows import _Rows, _text, _time
from .schema import actions

_a = actions.c


@dataclass(frozen=True, slots=True)
class ActionRow:
    ref: MessageRef
    action: str
    argument: str
    before: Any
    stage: str
    executed: bool
    at: datetime
    # What the action made, the id of a draft or of a job of the outbox,
    # and how a send ended. Empty for the other actions (schema 6).
    made: str | None = None
    ended: str | None = None
    # Why an action recorded only was held: hold, sender_check or stage.
    # Empty for one carried out and for a row older than schema 9.
    held: str | None = None


@dataclass(frozen=True, slots=True)
class OpenSend:
    """A forward sent whose end the outbox has not told yet: the id of its
    row, its message, the job and when it was sent."""

    action_id: int
    ref: MessageRef
    job: str
    at: datetime


class _Actions(_Rows):
    """The actions asked for a message, and whether each was done."""

    def add_action(
        self,
        ref: MessageRef,
        *,
        action: str,
        argument: str,
        before: Any,
        stage: str,
        executed: bool,
        now: datetime,
        held: str | None = None,
    ) -> int:
        """Record an action. Answers its id. ``held`` says why an action
        that is not carried out was held, when it is known."""
        statement = (
            sa.insert(actions)
            .values(
                account_id=ref.account_id,
                message_id=ref.message_id,
                action=action,
                argument=argument,
                before=json.dumps(before, sort_keys=True, ensure_ascii=False),
                stage=stage,
                executed=int(executed),
                at=_text(now),
                held=held,
            )
            .returning(_a.id)
        )
        with self._conn() as conn:
            return int(conn.execute(statement).scalar_one())

    def mark_action_executed(self, action_id: int, made: str | None = None) -> None:
        """Note that the action recorded as ``action_id`` was taken, with
        the id of what it made when there is one."""
        values: dict[str, Any] = {"executed": 1}
        if made is not None:
            values["made"] = made
        with self._conn() as conn:
            conn.execute(sa.update(actions).where(_a.id == action_id).values(values))

    def open_sends(self, limit: int) -> list[OpenSend]:
        """The forwards sent whose end is not known yet, the oldest first,
        at most ``limit``."""
        query = (
            sa.select(_a.id, _a.account_id, _a.message_id, _a.made, _a.at)
            .where(
                _a.action == "send_forward",
                _a.executed == 1,
                _a.made.is_not(None),
                _a.ended.is_(None),
            )
            .order_by(_a.id)
            .limit(limit)
        )
        with self._conn() as conn:
            return [
                OpenSend(
                    action_id=int(row[0]),
                    ref=MessageRef(account_id=row[1], message_id=row[2]),
                    job=row[3],
                    at=_time(row[4]),
                )
                for row in conn.execute(query)
            ]

    def end_action(self, action_id: int, ended: str) -> None:
        """Note how the action recorded as ``action_id`` ended: a send by
        its job, a message handed on by its answer."""
        with self._conn() as conn:
            conn.execute(
                sa.update(actions).where(_a.id == action_id).values(ended=ended)
            )

    def mark_taken(
        self, ref: MessageRef, action: str, made: str | None = None, *, stage: str
    ) -> None:
        """Note that the actions ``action`` of a message in ``stage``,
        recorded and not taken and with no end, were taken after all: their
        answer did not come. ``made`` is the id of what they made, when it
        was found. A row of another stage stays as it is."""
        values: dict[str, Any] = {"executed": 1}
        if made is not None:
            values["made"] = made
        with self._conn() as conn:
            conn.execute(
                sa.update(actions).where(*_unsettled(ref, action, stage)).values(values)
            )

    def end_unsettled(
        self,
        ref: MessageRef,
        action: str,
        ended: str,
        *,
        stage: str,
        argument: str | None = None,
    ) -> None:
        """Note how the actions ``action`` of a message in ``stage``,
        recorded and not taken and with no end, ended: they are not taken
        again. With ``argument`` those of it alone, such as one target."""
        rows = _unsettled(ref, action, stage)
        if argument is not None:
            rows += (_a.argument == argument,)
        with self._conn() as conn:
            conn.execute(sa.update(actions).where(*rows).values(ended=ended))

    def drop_action(self, action_id: int) -> None:
        """Remove an action recorded before it was taken that the mailbox
        service then refused."""
        with self._conn() as conn:
            conn.execute(sa.delete(actions).where(_a.id == action_id))

    def executed_since(self, action: str, since: datetime) -> int:
        """How many actions ``action`` were carried out from ``since`` on."""
        query = sa.select(sa.func.count()).where(
            _a.action == action, _a.executed == 1, _a.at >= _text(since)
        )
        with self._conn() as conn:
            return int(conn.execute(query).scalar_one())

    def attempted_since(self, action: str, since: datetime) -> int:
        """How many actions ``action`` were carried out or ended from
        ``since`` on, whatever they ended in: for a hand-over, every call
        made, one per attempt."""
        query = sa.select(sa.func.count()).where(
            _a.action == action,
            sa.or_(_a.executed == 1, _a.ended.is_not(None)),
            _a.at >= _text(since),
        )
        with self._conn() as conn:
            return int(conn.execute(query).scalar_one())

    def actions(self, ref: MessageRef | None = None) -> list[ActionRow]:
        """The actions of a message, or of all, in the order they ran."""
        query = sa.select(
            _a.account_id,
            _a.message_id,
            _a.action,
            _a.argument,
            _a.before,
            _a.stage,
            _a.executed,
            _a.at,
            _a.made,
            _a.ended,
            _a.held,
        ).order_by(_a.id)
        if ref:
            query = query.where(*_of(ref))
        with self._conn() as conn:
            return [_action(row) for row in conn.execute(query)]


def _of(ref: MessageRef) -> tuple[sa.ColumnElement[bool], ...]:
    return (_a.account_id == ref.account_id, _a.message_id == ref.message_id)


def _unsettled(
    ref: MessageRef, action: str, stage: str
) -> tuple[sa.ColumnElement[bool], ...]:
    """The rows of ``action`` of a message in ``stage``, recorded and not
    taken and with no end, and not held: the rows a lost answer leaves.
    One recorded only because it was held names why, and is no such
    row."""
    return (
        *_of(ref),
        _a.action == action,
        _a.stage == stage,
        _a.executed == 0,
        _a.ended.is_(None),
        _a.held.is_(None),
    )


def _action(row: Any) -> ActionRow:
    return ActionRow(
        ref=MessageRef(account_id=row[0], message_id=row[1]),
        action=row[2],
        argument=row[3],
        before=json.loads(row[4]),
        stage=row[5],
        executed=bool(row[6]),
        at=_time(row[7]),
        made=row[8],
        ended=row[9],
        held=row[10],
    )
