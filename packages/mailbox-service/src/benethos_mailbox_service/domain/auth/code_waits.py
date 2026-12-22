"""The brake on guessing a code of an app, one per user (decided
2026-12-22): a wait that grows with the wrong codes.

Whoever tries codes knows the password already, and comes from as many
addresses as it likes. The brake per name alone lets ten a minute
through without end. After each ``ROUND`` wrong codes no code of an app
is taken for a while, a minute first and twice as long each time, up to
a day. A right second step clears nothing: each sign-in of the owner
would hand whoever guesses a new start. The count ages by itself, one
round for each day without a wrong code, and ends with what was guessed
at: the password known, or the second factor. A passkey and a recovery
code pass while it waits: neither can be guessed, and the owner is not
kept out.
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

# Wrong codes until a wait begins: those of one pending sign-in.
ROUND = CODE_TRIES
FIRST = timedelta(minutes=1)
LONGEST = timedelta(days=1)
# The rounds that reach the longest wait. More are not counted, so a long
# attack takes no longer to age than a day of it.
MOST_ROUNDS = 12
# How many users are remembered at most. Each entry took a right password.
MAX_USERS = 10_000


@dataclass
class _Wrong:
    """The wrong codes of a user, and until when none is taken."""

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
        aged = max((now - held.last) // LONGEST, 0) * ROUND
        held.count, held.last = max(held.count - aged, 0) + 1, now
        trim(
            self._wrong,
            MAX_USERS,
            gone=lambda wrong: False,
            age=lambda wrong: wrong.last,
        )
        if held.count % ROUND:
            return None
        rounds = min(held.count // ROUND, MOST_ROUNDS)
        held.count = rounds * ROUND
        wait = min(FIRST * 2 ** (rounds - 1), LONGEST)
        held.until = now + wait
        return wait

    def forget(self, user_id: str) -> None:
        """The user starts anew: what was guessed at is gone."""
        self._wrong.pop(user_id, None)
