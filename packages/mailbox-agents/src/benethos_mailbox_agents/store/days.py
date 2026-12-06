"""One day of the state file: how many messages were taken up, decided
and failed in it, the actions of the day by how they ended, and its
decisions. Read for the page of a day of the cockpit. A span of several
days is read the same way, with what was carried out by its argument and
the messages that failed, for the cockpit's overview."""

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
        newest = (
            sa.select(_s.account_id, _s.message_id, _s.prompt_version, _s.result, _s.at)
            .where(_s.step == "decision", _s.at >= start, _s.at < end)
            .order_by(_s.at.desc(), _s.id.desc())
            .limit(decisions)
        )
        with self._conn() as conn:
            found = Day(
                taken_up=int(conn.execute(taken).scalar_one()),
                decided=int(conn.execute(decided).scalar_one()),
                failed=int(conn.execute(failed).scalar_one()),
                actions=tuple(
                    DayAction(str(action), bool(executed), ended, int(count))
                    for action, executed, ended, count in conn.execute(acted)
                ),
                decisions=tuple(
                    DayDecision(
                        MessageRef(account_id=account, message_id=message),
                        str(version),
                        json.loads(result),
                        _time(at),
                    )
                    for account, message, version, result, at in (
                        conn.execute(newest) if decisions else ()
                    )
                ),
            )
        return found

    def done(
        self, since: datetime, until: datetime, *, named: frozenset[str]
    ) -> tuple[Done, ...]:
        """The actions carried out from ``since`` up to ``until``, by action
        and, for an action in ``named``, by its argument, such as a keyword
        or a folder. Any other action counts by itself alone, so an
        argument such as an address never leaves the store here."""
        start, end = _text(since), _text(until)
        argument = sa.case(
            (_a.action.in_(sorted(named)), _a.argument), else_=sa.literal("")
        ).label("argument")
        carried = (
            sa.select(_a.action, argument, sa.func.count())
            .where(_a.executed == 1, _a.at >= start, _a.at < end)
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
