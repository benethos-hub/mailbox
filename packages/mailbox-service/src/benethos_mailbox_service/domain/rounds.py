"""The background loops of the services: a round, then a pause, until the
service stops.

A round, the pause after it included, is a run (concept 7.10): it holds
one state of the settings from its start to its end, as the opener that
``each_round_in`` names hands it out.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Iterator
from contextlib import AbstractContextManager, contextmanager, nullcontext
from contextvars import ContextVar
from typing import NoReturn

from ..common.settable import Settable, value_now
from ..errors import StorageUnavailableError
from .activity import ActivityLog, Actor, system

# What each round of the loops started in this context runs in. A task
# takes it over from the context that started it.
_ROUND: ContextVar[Callable[[], AbstractContextManager[object]] | None] = ContextVar(
    "round", default=None
)


@contextmanager
def each_round_in(
    opener: Callable[[], AbstractContextManager[object]],
) -> Iterator[None]:
    """Every round of a loop started within runs in what ``opener``
    opens."""
    token = _ROUND.set(opener)
    try:
        yield
    finally:
        _ROUND.reset(token)


def a_round() -> AbstractContextManager[object]:
    """What a round runs in, for work that outlives the round that started
    it and begins one of its own, such as a sync after a server reported a
    change."""
    opener = _ROUND.get()
    return opener() if opener is not None else nullcontext()


async def rounds(
    one: Callable[[], Awaitable[None]],
    *,
    pause: Settable[float],
    sleep: Callable[[float], Awaitable[None]],
    activity: ActivityLog,
    by: Actor,
) -> NoReturn:
    """``one`` round after another, ``pause`` seconds apart, until
    cancelled. A failure ends its round and is recorded, never the loop.
    A database away is not recorded a round: the log says it once when
    it goes. The pause is then at least the seconds until the database
    is tried again. A ``pause`` that is a callable is asked when a round
    begins: a round ends with the pause it began with."""
    while True:
        with a_round():
            wait = value_now(pause)
            try:
                await one()
            except StorageUnavailableError as exc:
                wait = max(wait, float(exc.retry_after))
            except Exception as exc:
                activity.record(system.RoundFailed(by=by, error=exc))
            await sleep(wait)
