"""Tables in memory that must not grow without bound, for the services.

What a caller can make the service remember, one entry per source, user
or domain, is capped: the entries that no longer count go first, then
the oldest.
"""

from __future__ import annotations

from collections.abc import Callable, Hashable
from typing import Any, Generic, TypeVar

K = TypeVar("K", bound=Hashable)
V = TypeVar("V")

# How many things told once are remembered, unless the caller says.
MOST_TOLD = 10_000


def trim(
    table: dict[K, V],
    most: int,
    *,
    gone: Callable[[V], bool],
    age: Callable[[V], Any],
    dropped: Callable[[K], object] = lambda key: None,
) -> None:
    """Keep at most ``most`` entries. Those ``gone`` picks go first, then
    those whose ``age`` is least. ``dropped`` hears of each key removed."""
    if len(table) <= most:
        return
    for key in [k for k, value in table.items() if gone(value)]:
        del table[key]
        dropped(key)
    while len(table) > most:
        key = min(table, key=lambda k: age(table[k]))
        del table[key]
        dropped(key)


class ToldOnce(Generic[K]):
    """What was said once and is not said again, up to ``most`` of it: the
    oldest is forgotten first, and said once more when it comes back."""

    def __init__(self, most: int = MOST_TOLD) -> None:
        self._most = most
        # A dict keeps the order they came in.
        self._told: dict[K, None] = {}

    def first(self, key: K) -> bool:
        """Whether ``key`` was not told yet. From now on it was."""
        if key in self._told:
            return False
        self._told[key] = None
        if len(self._told) > self._most:
            del self._told[next(iter(self._told))]
        return True

    def __len__(self) -> int:
        return len(self._told)
