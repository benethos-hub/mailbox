"""The end of the answer a call of a tool is part of. A tool returns
before its answer is written, so what holds something until its client
took the answer, as ``handover`` holds its turn, waits for this end."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar


class Answer:
    """One answer on its way, over HTTP the whole request it answers."""

    def __init__(self) -> None:
        self._ended = False
        self._then: list[Callable[[], None]] = []

    def then(self, do: Callable[[], None]) -> None:
        """Calls ``do`` once the answer ended, now where it did."""
        if self._ended:
            do()
        else:
            self._then.append(do)

    def end(self) -> None:
        """The client took the answer, or it is given up."""
        self._ended = True
        waiting, self._then = self._then, []
        for do in waiting:
            do()


_answer: ContextVar[Answer | None] = ContextVar("answer", default=None)


@contextmanager
def answering(answer: Answer | None) -> Iterator[None]:
    """``answer`` as the one the tools called inside are part of. None
    where nobody tells its end, as over stdio."""
    token = _answer.set(answer)
    try:
        yield
    finally:
        _answer.reset(token)


def once_answered(do: Callable[[], None]) -> None:
    """Calls ``do`` when the answer of this call ended, now where nobody
    tells it."""
    answer = _answer.get()
    if answer is None:
        do()
    else:
        answer.then(do)
