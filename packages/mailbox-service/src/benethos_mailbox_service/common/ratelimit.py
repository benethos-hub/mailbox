"""Pacing: a token bucket and a backoff, for the providers, the domain
and the web layer's limit on requests.

Clock, sleep and randomness are injectable, so tests run without waiting.
"""

from __future__ import annotations

import logging
import random
import time
from collections.abc import Callable

from benethos_mailbox_common.values import pauses

Clock = Callable[[], float]
Sleep = Callable[[float], None]

# DEBUG alone: the data layer decides nothing (docs/mailbox-service/LOGGING.md rule
# 6.2).
log = logging.getLogger(__name__)


class TokenBucket:
    """At most ``per_minute`` requests a minute, bursts up to ``burst``."""

    def __init__(
        self,
        per_minute: float,
        burst: int,
        clock: Clock = time.monotonic,
        sleep: Sleep = time.sleep,
        name: str = "a request",
    ) -> None:
        """``name`` is what the bucket paces, for the log line of a wait."""
        if per_minute <= 0 or burst < 1:
            raise ValueError("the rate and the burst must be positive")
        self._name = name
        self._rate = per_minute / 60.0
        self._burst = float(burst)
        self._tokens = float(burst)
        self._clock = clock
        self._sleep = sleep
        self._last = clock()

    def acquire(self) -> None:
        """Take one token, waiting for it if the bucket is empty."""
        self._refill()
        if self._tokens < 1:
            wait = (1 - self._tokens) / self._rate
            log.debug("paced %s: waited %.0f ms", self._name, wait * 1000)
            self._sleep(wait)
            self._refill()
        self._tokens -= 1

    def take(self) -> float:
        """Take one token without waiting. 0 when one was taken, else the
        seconds until the next one is there."""
        self._refill()
        if self._tokens < 1:
            return (1 - self._tokens) / self._rate
        self._tokens -= 1
        return 0.0

    def full(self) -> bool:
        """Whether the whole burst is there, so nobody took from it for as
        long as it takes to fill."""
        self._refill()
        return self._tokens >= self._burst

    def _refill(self) -> None:
        now = self._clock()
        self._tokens = min(self._burst, self._tokens + (now - self._last) * self._rate)
        self._last = now


def backoff(
    attempt: int,
    base: float = 0.5,
    cap: float = 900.0,
    jitter: Callable[[float, float], float] = random.uniform,
) -> float:
    """Seconds to wait before retry ``attempt`` (0-based): exponential, with
    full jitter so that many accounts do not retry in step."""
    return jitter(0.0, pauses.doubled(base, attempt, cap))
