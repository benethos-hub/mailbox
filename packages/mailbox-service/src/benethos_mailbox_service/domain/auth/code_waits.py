"""The brake on guessing a code of an app, one per user (decided
2026-12-22): a wait that grows with the wrong codes in a row.

Whoever tries codes knows the password already, and comes from as many
addresses as it likes. The brake per name alone lets ten a minute
through without end. After each ``ROUND`` wrong codes no code of an app
is taken for a while, a minute first and twice as long each time, up to
a day. A right second step clears it. A passkey and a recovery code
pass while it waits: neither can be guessed, and the owner is not kept
out.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta

from ...common.bounded import trim
from ...common.clock import utc_now
from ...errors import CodeWaitError
from .factors import CODE_TRIES

# Wrong codes in a row until a wait begins: those of one pending sign-in.
ROUND = CODE_TRIES
FIRST = timedelta(minutes=1)
LONGEST = timedelta(days=1)
# How many users are remembered at most. Each entry took a right password.
MAX_USERS = 10_000


@dataclass
class _Wrong:
    """The wrong codes of a user in a row, and until when none is taken."""

    count: int
    last: datetime
    until: datetime | None = None


class CodeWaits:
    def __init__(self, clock: Callable[[], datetime] = utc_now) -> None:
        self._clock = clock
        self._wrong: dict[str, _Wrong] = {}

    def check(self, user_id: str) -> None:
        """``CodeWaitError`` while no code of the user's app is taken."""
        held = self._wrong.get(user_id)
        now = self._clock()
        if held is None or held.until is None or held.until <= now:
            return
        raise CodeWaitError(math.ceil((held.until - now).total_seconds()))

    def failed(self, user_id: str) -> timedelta | None:
        """One more wrong code: the wait it began, None without one."""
        now = self._clock()
        held = self._wrong.setdefault(user_id, _Wrong(0, now))
        held.count, held.last = held.count + 1, now
        trim(
            self._wrong,
            MAX_USERS,
            gone=lambda wrong: False,
            age=lambda wrong: wrong.last,
        )
        if held.count % ROUND:
            return None
        # The exponent stops where the longest is reached.
        rounds = min(held.count // ROUND - 1, 16)
        wait = min(FIRST * 2**rounds, LONGEST)
        held.until = now + wait
        return wait

    def succeeded(self, user_id: str) -> None:
        """A right second step clears the user."""
        self._wrong.pop(user_id, None)
