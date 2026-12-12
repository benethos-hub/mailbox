"""One day of the state file: how many messages were taken up, decided
and failed in it, the actions of the day by how they ended, and its
decisions. Read for the page of a day of the cockpit. A span of several
days is read the same way, with what was carried out by its argument, the
messages that failed and the actions held for a sender check that did not
pass, for the cockpit's overview."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime
from typing import Any

import sqlalchemy as sa

from ..records import MessageRef
from .rows import _Rows, _text, _time
from .schema import actions, messages, steps

_m, _s, _a = messages.c, steps.c, actions.c
# The text of a result read as JSON: PostgreSQL casts it, SQLite reads
# its text as it is, since a cast to JSON there would make it a number.
_JSON = sa.JSON().with_variant(sa.Text(), "sqlite")


@dataclass(frozen=True, slots=True)
class DayAction:
    """How many actions of one kind the day holds, carried out or
    recorded only, and how those ended that have an end."""

    action: str
    executed: bool
    ended: str | None
    count: int


@dataclass(frozen=True, slots=True)
class DayDecision:
    """A decision of the day: the message, the version it was made with,
    what it says and when."""

    ref: MessageRef
    prompt_version: str
    result: dict[str, Any]
    at: datetime


@dataclass(frozen=True, slots=True)
class Day:
    """What one day of the state holds. ``decided`` counts the decisions,
    so a message decided twice, as by ``backfill``, counts twice."""

    taken_up: int
    decided: int
    failed: int
    actions: tuple[DayAction, ...]
    decisions: tuple[DayDecision, ...] = ()


@dataclass(frozen=True, slots=True)
class Done:
    """How many actions of one kind with one argument were carried out. The
    argument is empty for an action whose argument was not asked for."""

    action: str
    argument: str
    count: int


@dataclass(frozen=True, slots=True)
class Unchecked:
    """An action held because the sender check of its message did not
    pass: the message, the action, its argument, empty for an action whose
    argument was not asked for, and when it was recorded."""

    ref: MessageRef
    action: str
    argument: str
    at: datetime


def _newest(start: str, end: str, limit: int) -> sa.Select[Any]:
    """The newest ``limit`` decisions from ``start`` up to ``end``."""
    return (
        sa.select(_s.account_id, _s.message_id, _s.prompt_version, _s.result, _s.at)
        .where(_s.step == "decision", _s.at >= start, _s.at < end)
        .order_by(_s.at.desc(), _s.id.desc())
        .limit(limit)
    )


def _decisions(conn: sa.Connection, query: sa.Select[Any]) -> tuple[DayDecision, ...]:
    return tuple(
        DayDecision(
            MessageRef(account_id=account, message_id=message),
            str(version),
            json.loads(result),
            _time(at),
        )
        for account, message, version, result, at in conn.execute(query)
    )


class _Days(_Rows):
    """One day of the state, from ``since`` up to ``until``."""

    def day(self, since: datetime, until: datetime, *, decisions: int = 0) -> Day:
        """The day from ``since`` up to ``until``, with its newest
        ``decisions`` decisions, none by default."""
        start, end = _text(since), _text(until)
        taken = sa.select(sa.func.count()).where(_m.created >= start, _m.created < end)
        failed = sa.select(sa.func.count()).where(
            _m.state == "failed", _m.updated >= start, _m.updated < end
        )
        decided = sa.select(sa.func.count()).where(
            _s.step == "decision", _s.at >= start, _s.at < end
        )
        acted = (
            sa.select(_a.action, _a.executed, _a.ended, sa.func.count())
            .where(_a.at >= start, _a.at < end)
            .group_by(_a.action, _a.executed, _a.ended)
            .order_by(_a.action, _a.executed.desc(), _a.ended)
        )
        newest = _newest(start, end, decisions)
        with self._conn() as conn:
            found = Day(
                taken_up=int(conn.execute(taken).scalar_one()),
                decided=int(conn.execute(decided).scalar_one()),
                failed=int(conn.execute(failed).scalar_one()),
                actions=tuple(
                    DayAction(str(action), bool(executed), ended, int(count))
                    for action, executed, ended, count in conn.execute(acted)
                ),
                decisions=_decisions(conn, newest) if decisions else (),
            )
        return found

    def labelled(
        self, since: datetime, until: datetime, *, labels: frozenset[str], limit: int
    ) -> tuple[DayDecision, ...]:
        """The newest ``limit`` decisions from ``since`` up to ``until``
        whose label is one of ``labels``, read apart from the others, so
        many decisions of other labels never push them out."""
        if not labels:
            return ()
        start, end = _text(since), _text(until)
        label = sa.cast(_s.result, _JSON)["label"].as_string()
        newest = _newest(start, end, limit).where(label.in_(sorted(labels)))
        with self._conn() as conn:
            return _decisions(conn, newest)

    def done(
        self,
        since: datetime,
        until: datetime,
        *,
        named: frozenset[str],
        sent_only: frozenset[str] = frozenset(),
    ) -> tuple[Done, ...]:
        """The actions carried out from ``since`` up to ``until``, by action
        and, for an action in ``named``, by its argument, such as a keyword
        or a folder. Any other action counts by itself alone, so an
        argument such as an address never leaves the store here. An action
        in ``sent_only`` counts only where it ended ``sent``: carried out
        means given to the outbox, which may still fail to send it."""
        start, end = _text(since), _text(until)
        argument = sa.case(
            (_a.action.in_(sorted(named)), _a.argument), else_=sa.literal("")
        ).label("argument")
        carried = (
            sa.select(_a.action, argument, sa.func.count())
            .where(_a.executed == 1, _a.at >= start, _a.at < end)
            .where(sa.or_(_a.action.not_in(sorted(sent_only)), _a.ended == "sent"))
            .group_by(_a.action, argument)
            .order_by(_a.action, argument)
        )
        with self._conn() as conn:
            return tuple(
                Done(str(action), str(found or ""), int(count))
                for action, found, count in conn.execute(carried)
            )

    def failures(
        self, since: datetime, until: datetime, *, limit: int
    ) -> tuple[MessageRef, ...]:
        """The messages that ended ``failed`` from ``since`` up to
        ``until``, the newest first, at most ``limit``."""
        start, end = _text(since), _text(until)
        newest = (
            sa.select(_m.account_id, _m.message_id)
            .where(_m.state == "failed", _m.updated >= start, _m.updated < end)
            .order_by(_m.updated.desc(), _m.account_id, _m.message_id)
            .limit(limit)
        )
        with self._conn() as conn:
            return tuple(
                MessageRef(account_id=account, message_id=message)
                for account, message in conn.execute(newest)
            )

    def unchecked(
        self,
        since: datetime,
        until: datetime,
        *,
        named: frozenset[str],
        limit: int,
    ) -> tuple[Unchecked, ...]:
        """The actions recorded from ``since`` up to ``until`` and held
        because the sender check did not pass, the newest first, at most
        ``limit``. One carried out later for the same message, with the
        same action and argument, no longer waits and is left out. The
        argument is read for an action in ``named`` alone, as in
        :meth:`done`."""
        start, end = _text(since), _text(until)
        later = actions.alias("later")
        argument = sa.case(
            (_a.action.in_(sorted(named)), _a.argument), else_=sa.literal("")
        ).label("argument")
        carried = sa.exists().where(
            later.c.account_id == _a.account_id,
            later.c.message_id == _a.message_id,
            later.c.action == _a.action,
            later.c.argument == _a.argument,
            later.c.executed == 1,
            later.c.id > _a.id,
        )
        held = (
            sa.select(_a.account_id, _a.message_id, _a.action, argument, _a.at)
            .where(
                _a.held == "sender_check",
                _a.executed == 0,
                _a.at >= start,
                _a.at < end,
                ~carried,
            )
            .order_by(_a.at.desc(), _a.id.desc())
            .limit(limit)
        )
        with self._conn() as conn:
            return tuple(
                Unchecked(
                    MessageRef(account_id=account, message_id=message),
                    str(action),
                    str(found or ""),
                    _time(at),
                )
                for account, message, action, found, at in conn.execute(held)
            )
