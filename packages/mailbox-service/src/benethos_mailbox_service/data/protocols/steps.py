"""One step towards a mail server in a worker thread, bounded as a whole.

IMAP, POP3 and SMTP run on libraries that block, and their timeout counts
for each read alone: a server that sends its answer drop by drop meets
none. A thread cannot be ended from outside, so when a step takes too long
the event loop shuts the socket it reads from, and the read ends.

``bounded`` runs a step. The ``Line`` of each connection knows its socket,
and tells the step that uses it. On Windows a read that waits with nothing
arriving ends at its own timeout, so a step ends at its bound and at most
one such timeout after it. ``too_much`` ends an answer that is too long.
"""

from __future__ import annotations

import math
import socket
import threading
import time
import weakref
from collections.abc import Callable
from contextlib import suppress
from contextvars import ContextVar
from typing import TypeVar

import anyio

from ...errors import (
    AccountChangedError,
    OutcomeUnknownError,
    ProviderError,
    ProviderUnavailableError,
)

T = TypeVar("T")
S = TypeVar("S", bound=socket.socket)

TOO_SLOW = "the mail server did not finish in time"
# How long a cancelled step may go on.
GRACE = 5.0


class Line:
    """The socket of one connection, the newest where it connects anew."""

    def __init__(self) -> None:
        self._socket: weakref.ref[socket.socket] | None = None

    def opened(self, made: S) -> S:
        """``made`` is the socket now, told to the step that opens it."""
        self._socket = weakref.ref(made)
        self.used()
        return made

    def used(self) -> None:
        """The step under way uses this connection."""
        step = _STEP.get()
        if step is not None:
            step.use(self)

    def cut(self) -> None:
        """End what is read from the socket now, and what will be."""
        found = self._socket() if self._socket is not None else None
        if found is not None:
            with suppress(OSError):
                # Not the method of a TLS socket: it would take the TLS
                # state away from the thread that reads.
                socket.socket.shutdown(found, socket.SHUT_RDWR)

    def close(self) -> None:
        """Close the socket of a connection that did not come about, where
        the library leaves it open."""
        found = self._socket() if self._socket is not None else None
        if found is not None:
            with suppress(OSError):
                # ``close`` alone waits for the file a library reads from.
                descriptor = found.detach()
                if descriptor != -1:
                    socket.close(descriptor)


def too_much(sock: socket.socket) -> ProviderError:
    """The refusal of an answer that goes beyond what is read of one. The
    connection ends: what is left of the answer is in the way of the next."""
    with suppress(OSError):
        sock.shutdown(socket.SHUT_RDWR)
    return ProviderError("the mail server sent more than an answer may hold")


class _Step:
    """What the event loop and the thread of one step share."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._lines: list[Line] = []
        # Counted from the first connection: a wait for the account's rate
        # before it is none of the server's.
        self._began: float | None = None
        self.over = False

    def use(self, line: Line) -> None:
        with self._lock:
            if self._began is None:
                self._began = time.monotonic()
            if line not in self._lines:
                self._lines.append(line)
            over = self.over
        if over:
            line.cut()
            raise ProviderUnavailableError(TOO_SLOW)

    def left(self, seconds: float) -> float:
        with self._lock:
            began = self._began
        return seconds if began is None else began + seconds - time.monotonic()

    def end(self) -> None:
        with self._lock:
            self.over = True
            lines = list(self._lines)
        for line in lines:
            line.cut()


_STEP: ContextVar[_Step | None] = ContextVar("step", default=None)


def step_over() -> bool:
    """Whether the step under way took too long: it tries nothing again."""
    step = _STEP.get()
    return step is not None and step.over


async def _watch(
    step: _Step, finished: anyio.Event, seconds: float, grace: float | None
) -> None:
    """End ``step`` at its bound, or ``grace`` seconds after a cancel."""

    async def passes() -> None:
        """Until the bound, or until the step is done."""
        while not finished.is_set() and (left := step.left(seconds)) > 0:
            with anyio.move_on_after(left):
                await finished.wait()

    try:
        await passes()
    except anyio.get_cancelled_exc_class():
        with (
            anyio.CancelScope(shield=True),
            anyio.move_on_after(math.inf if grace is None else grace),
        ):
            await passes()
        raise
    finally:
        if not finished.is_set():
            step.end()


async def bounded(
    step: Callable[[], T], seconds: float, *, grace: float | None = GRACE
) -> T:
    """``step`` in a worker thread, ended when it takes longer than
    ``seconds`` in all: a ``ProviderUnavailableError``, or for a send that
    may have gone out what the send says. A cancel, as at a stop of the
    service, waits ``grace`` seconds for the step and then ends it: long
    enough for a server that answers to finish what it began, such as a
    move. Without a grace it waits for the bound, for a send."""
    mine, finished = _Step(), anyio.Event()
    answers: list[T] = []

    def run() -> T:
        _STEP.set(mine)
        return step()

    try:
        async with anyio.create_task_group() as group:
            group.start_soon(_watch, mine, finished, seconds, grace)
            try:
                # Waits for the thread, cancelled or not.
                answers.append(await anyio.to_thread.run_sync(run))
            finally:
                finished.set()
    except ExceptionGroup as raised:
        # The group wraps what the step raised, and nothing else raises.
        [failure] = raised.exceptions
        if mine.over and not isinstance(
            failure, OutcomeUnknownError | AccountChangedError
        ):
            raise ProviderUnavailableError(TOO_SLOW) from None
        raise failure from None
    except anyio.get_cancelled_exc_class():
        if not answers:
            raise
        # The step is done, and what it did is told. The cancel reaches the
        # caller at its next await.
    return answers[0]
