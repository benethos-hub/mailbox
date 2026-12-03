"""One day of the state file: how many messages were taken up, decided
and failed in it, the actions of the day by how they ended, and its
decisions. Read for the page of a day of the cockpit."""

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
