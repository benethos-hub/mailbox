"""One turn at a time, shared out by caller: who had the last turn longest
ago, or none yet, has the next one. So a caller that asks for many at once
waits behind the others and keeps none of them out."""

from __future__ import annotations

from dataclasses import dataclass, field

import anyio


@dataclass(eq=False, slots=True)
class _Waiting:
    who: str
    given: anyio.Event = field(default_factory=anyio.Event)


class Turns:
    """The turns of one thing only one call may do at a time. Whoever
    took a turn gives it back, from any task."""

    def __init__(self) -> None:
        self._taken = False
        # In the order they came.
        self._waiting: list[_Waiting] = []
        # The number of each caller's last turn, while any is taken.
        self._last: dict[str, int] = {}
        self._count = 0

    async def take(self, who: str) -> None:
        """Waits for the turn of ``who``."""
        if not self._taken:
            self._to(who)
            return
        one = _Waiting(who)
        self._waiting.append(one)
        try:
            await one.given.wait()
        except BaseException:
            if one in self._waiting:
                self._waiting.remove(one)
            else:
                # Given in the moment the wait was given up.
                self.give_back()
            raise

    def give_back(self) -> None:
        """Ends the turn, the next one begins at once."""
        if not self._waiting:
            self._taken = False
            self._last.clear()
            return
        # Of two alike the one that came first.
        one = min(self._waiting, key=lambda each: self._last.get(each.who, 0))
        self._waiting.remove(one)
        self._to(one.who)
        one.given.set()

    def _to(self, who: str) -> None:
        self._taken = True
        self._count += 1
        self._last[who] = self._count
