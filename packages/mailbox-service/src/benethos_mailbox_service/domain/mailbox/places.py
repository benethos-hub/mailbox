"""Where each list across accounts stands, kept by the service between two
of its pages (decided 2026-12-22).

The place of a list names a cursor of each account and the messages given
of the page begun there: thousands of characters with many accounts, which
a model that lists mail reads and writes again for each page. So the
service keeps it in memory and hands out a short name for it.

A name stands for its page as long as it is kept: asked again, it answers
the same page. It belongs to the user it was given to. Kept are the last
of each user, so one caller pushes out no other's, and a number for all,
for a day after their last use. One dropped, and one from before the
service started last, is refused as any cursor nobody handed out: the list
starts again.
"""

from __future__ import annotations

from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta

# Named apart from a secret of its own.
from benethos_mailbox_common.values import secret as secret_values

from ...common.clock import utc_now
from ...errors import BadRequestError
from ..paging import INVALID

PREFIX = "x_"
LASTS = timedelta(days=1)
OF_A_USER = 50
OF_ALL = 1000


@dataclass(slots=True)
class _Place:
    user_id: str
    text: str
    used: datetime


class Places:
    """The places, the one used last at the end."""

    def __init__(self, clock: Callable[[], datetime] = utc_now) -> None:
        self._clock = clock
        self._kept: OrderedDict[str, _Place] = OrderedDict()

    def keep(self, user_id: str, text: str) -> str:
        """The cursor that stands for ``text``, for this user alone."""
        now = self._clock()
        self._drop_old(now)
        own = [name for name, place in self._kept.items() if place.user_id == user_id]
        for name in own[: max(0, len(own) - OF_A_USER + 1)]:
            del self._kept[name]
        while len(self._kept) >= OF_ALL:
            self._kept.popitem(last=False)
        name = f"{PREFIX}{secret_values.token(secret_values.SHORT)}"
        self._kept[name] = _Place(user_id, text, now)
        return name

    def at(self, user_id: str, cursor: str) -> str:
        """What ``keep`` kept under ``cursor``, refused for another user and
        once it is dropped."""
        now = self._clock()
        self._drop_old(now)
        place = self._kept.get(cursor)
        if place is None or place.user_id != user_id:
            raise BadRequestError(INVALID)
        place.used = now
        self._kept.move_to_end(cursor)
        return place.text

    def __len__(self) -> int:
        return len(self._kept)

    def _drop_old(self, now: datetime) -> None:
        while self._kept:
            place = next(iter(self._kept.values()))
            if now - place.used <= LASTS:
                return
            self._kept.popitem(last=False)
