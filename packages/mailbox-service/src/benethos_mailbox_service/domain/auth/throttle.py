"""Slowing down guessed credentials (CONCEPT 7.5).

A source, normally the client address, that fails to sign in ``limit``
times within ``window`` is locked out for ``lockout``. During the lockout
every attempt from that source answers "too many attempts" without the
credential being checked, so a guesser learns nothing while locked. A
successful sign-in clears the source's failures.

The throttle knows nothing of the credential: a bearer token, a password,
a second factor later all count the same way. Every sign-in path hands
its source to ``AuthService``, which asks the throttle and tells it of
each failure: before the password is hashed, and after a token turned
out wrong, since a valid token passes a locked source. The same class
also slows down one user name.

The state is in memory and per process. A restart forgets it, which is
acceptable for what it prevents: an online guess at a password. The
number of sources kept is capped, so spoofed sources cannot grow the
memory without bound.
"""

from __future__ import annotations

import math
from collections import OrderedDict, deque
from collections.abc import Callable
from datetime import datetime, timedelta

from ...common.bounded import trim
from ...common.clock import utc_now
from ...common.settable import Settable, value_now
from ...errors import RateLimitedError

LIMIT = 10
WINDOW = timedelta(minutes=15)
LOCKOUT = timedelta(minutes=15)
# How many sources are remembered at most. The oldest is forgotten first.
MAX_SOURCES = 10_000


class SignInThrottle:
    """``limit``, ``window`` and ``lockout`` are read when they are used:
    the limit and the window at each failure, so the failures counted
    stay, and the lockout when a source is locked, which keeps the end
    it was given."""

    def __init__(
        self,
        limit: Settable[int] = LIMIT,
        window: Settable[timedelta] = WINDOW,
        lockout: Settable[timedelta] = LOCKOUT,
        max_sources: int = MAX_SOURCES,
        clock: Callable[[], datetime] = utc_now,
    ) -> None:
        if value_now(limit) < 1 or max_sources < 1:
            raise ValueError("the limit and the number of sources must be positive")
        self._limit = limit
        self._window = window
        self._lockout = lockout
        self._max_sources = max_sources
        self._clock = clock
        # Per source: when it failed, oldest first, ordered by last use so
        # the least recent is dropped first. A locked source is in
        # ``_locked`` alone, until when.
        self._failures: OrderedDict[str, deque[datetime]] = OrderedDict()
        self._locked: dict[str, datetime] = {}

    @property
    def lockout(self) -> timedelta:
        """How long a source that failed too often waits."""
        return value_now(self._lockout)

    def check(self, source: str) -> bool:
        """Raises ``RateLimitedError`` while ``source`` is locked out. True
        when a lockout of ``source`` ended since the last check."""
        until = self._locked.get(source)
        if until is None:
            return False
        now = self._clock()
        if until <= now:
            del self._locked[source]
            self._failures.pop(source, None)
            return True
        seconds = math.ceil((until - now).total_seconds())
        raise RateLimitedError(
            f"too many failed sign-in attempts, try again in {seconds} seconds",
            retry_after=seconds,
        )

    def failed(self, source: str) -> bool:
        """One more failed attempt. The ``limit``-th within ``window`` locks
        the source out: then True. During a lockout it counts nothing: the
        lockout keeps its end and is told once."""
        now = self._clock()
        until = self._locked.get(source)
        if until is not None:
            if until > now:
                return False
            del self._locked[source]
        failures = self._failures.pop(source, None) or deque()
        window = value_now(self._window)
        while failures and now - failures[0] > window:
            failures.popleft()
        failures.append(now)
        self._failures[source] = failures
        # Failures of the least recent source are forgotten, never a
        # lockout: a flood of spoofed sources must not free a locked one.
        while len(self._failures) > self._max_sources:
            self._failures.popitem(last=False)
        if len(failures) >= max(1, value_now(self._limit)):
            self._locked[source] = now + self.lockout
            del self._failures[source]
            self._trim_locks(now)
            return True
        return False

    def _trim_locks(self, now: datetime) -> None:
        """Lockouts that ran out go first, then those ending soonest."""
        trim(
            self._locked,
            self._max_sources,
            gone=lambda until: until <= now,
            age=lambda until: until,
        )

    def succeeded(self, source: str) -> None:
        """A successful sign-in clears the source."""
        self._failures.pop(source, None)
        self._locked.pop(source, None)
