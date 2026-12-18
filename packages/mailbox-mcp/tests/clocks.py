"""A clock that moves only when a test moves it: ``Seconds`` for the
monotonic time the callers of a server are kept by."""

from __future__ import annotations


class Seconds:
    """A monotonic clock in seconds a test moves by hand."""

    def __init__(self, now: float = 1000.0) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now
