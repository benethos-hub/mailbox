"""Care towards one account's server: retries, pauses, rejected logins."""

from __future__ import annotations

import pytest

from benethos_mailbox_service.data.providers import Timing
from benethos_mailbox_service.data.providers.guard import Guard, Pace
from benethos_mailbox_service.errors import (
    ProviderAuthError,
    ProviderError,
    ProviderUnavailableError,
)

from ...clocks import Seconds


def guard(
    time: Seconds, first_pause: float = 30.0, longest_pause: float = 900.0
) -> Guard:
    """A guard with room for every request, on ``time``."""
    return Guard(
        Pace(per_minute=6000, first_pause=first_pause, longest_pause=longest_pause),
        Timing(clock=time, sleep=time.sleep, jitter=lambda low, high: high),
    )


class Steps:
    """A step that fails as it is told, in turn, then answers."""

    def __init__(self, *failures: Exception) -> None:
        self.failures = list(failures)
        self.runs = 0
        self.dropped = 0

    def step(self) -> str:
        self.runs += 1
        if self.failures:
            raise self.failures.pop(0)
        return "done"

    def drop(self) -> None:
        self.dropped += 1


def down() -> ProviderUnavailableError:
    return ProviderUnavailableError("no answer")


def test_an_unreachable_server_is_tried_again() -> None:
    time = Seconds()
    steps = Steps(down(), down())
    assert guard(time).attempts(steps.step, steps.drop) == "done"
    assert steps.runs == 3
    assert steps.dropped == 2
    assert len(time.sleeps) == 2


def test_after_the_last_attempt_the_server_rests_longer_each_time() -> None:
    time = Seconds()
    watched = guard(time, first_pause=30, longest_pause=50)
    for pause in (30, 50, 50):
        steps = Steps(down(), down(), down())
        with pytest.raises(ProviderUnavailableError):
            watched.attempts(steps.step, steps.drop)
        with pytest.raises(ProviderUnavailableError, match="next attempt"):
            watched.check()
        time.now += pause - 1
        with pytest.raises(ProviderUnavailableError):
            watched.check()
        time.now += 1
        watched.check()


def test_the_pause_stays_the_longest_after_many_failures_in_a_row() -> None:
    time = Seconds()
    watched = Guard(
        Pace(per_minute=6000, attempts=1, first_pause=30.0, longest_pause=900.0),
        Timing(clock=time, sleep=time.sleep, jitter=lambda low, high: high),
    )
    for _ in range(1100):
        steps = Steps(down())
        with pytest.raises(ProviderUnavailableError):
            watched.attempts(steps.step, steps.drop)
        time.now += 900
    steps = Steps(down())
    with pytest.raises(ProviderUnavailableError):
        watched.attempts(steps.step, steps.drop)
    time.now += 899
    with pytest.raises(ProviderUnavailableError, match="next attempt"):
        watched.check()
    time.now += 1
    watched.check()


def test_another_failure_is_not_tried_again() -> None:
    time = Seconds()
    steps = Steps(ProviderError("refused"))
    with pytest.raises(ProviderError, match="refused"):
        guard(time).attempts(steps.step, steps.drop)
    assert (steps.runs, steps.dropped) == (1, 1)


def test_a_rejected_login_blocks_until_reset() -> None:
    time = Seconds()
    watched = guard(time)
    steps = Steps(ProviderAuthError("wrong password"))
    with pytest.raises(ProviderAuthError):
        watched.attempts(steps.step, steps.drop)
    with pytest.raises(ProviderAuthError, match="rejected the login before"):
        watched.once(lambda: "sent")
    assert steps.runs == 1
    watched.reset()
    assert watched.once(lambda: "sent") == "sent"


def test_once_runs_while_the_server_rests() -> None:
    """A send over SMTP may reach another server than the resting one."""
    time = Seconds()
    watched = guard(time)
    steps = Steps(down(), down(), down())
    with pytest.raises(ProviderUnavailableError):
        watched.attempts(steps.step, steps.drop)
    assert watched.once(lambda: "sent") == "sent"


def test_a_higher_rate_lets_the_next_request_pass_at_once() -> None:
    time = Seconds()
    pace = [Pace(per_minute=1, burst=1)]
    paced = Guard(lambda: pace[0], Timing(clock=time, sleep=time.sleep))
    paced.acquire()
    paced.acquire()
    assert time.sleeps == [60.0]
    # Asked at the next step: the same guard, no new adapter.
    pace[0] = Pace(per_minute=6000, burst=10)
    paced.acquire()
    assert time.sleeps == [60.0]


def test_what_the_guard_holds_survives_a_change_of_its_pace() -> None:
    time = Seconds()
    pace = [Pace(per_minute=6000, first_pause=30, longest_pause=900)]
    watched = Guard(
        lambda: pace[0],
        Timing(clock=time, sleep=time.sleep, jitter=lambda low, high: high),
    )
    steps = Steps(down(), down(), down())
    with pytest.raises(ProviderUnavailableError):
        watched.attempts(steps.step, steps.drop)
    pace[0] = Pace(per_minute=6000, attempts=1, first_pause=10, longest_pause=20)
    # The pause the server got stays.
    time.now += 29
    with pytest.raises(ProviderUnavailableError, match="next attempt"):
        watched.check()
    time.now += 1
    # The attempts and the pause after the next failure are the new ones.
    steps = Steps(down())
    with pytest.raises(ProviderUnavailableError):
        watched.attempts(steps.step, steps.drop)
    assert steps.runs == 1
    time.now += 19
    with pytest.raises(ProviderUnavailableError):
        watched.check()
    time.now += 1
    watched.check()
