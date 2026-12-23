"""The newest lines of the service log, in memory, for the log page.

A handler beside the one on stderr: it keeps the last ``KEPT`` lines of
requests and the last ``KEPT`` others of this process, a noted secret
masked in each. Two stores, since anyone can make requests, and theirs
would push out the warning somebody looks for. Nothing is stored on a
disk, so a restart starts it empty.
"""

from __future__ import annotations

import itertools
import logging
import threading
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime

from benethos_mailbox_common.log import redact

from ..common import shown_text

# How many lines of requests, and how many others.
KEPT = 1000
# What a line holds of its message at most, and as much of its traceback:
# the start and the end. The log on stderr has the whole.
LONGEST = 8000
# The logger of the line uvicorn writes for every request.
REQUESTS = "uvicorn.access"

# Only its traceback text is used.
_TRACEBACK = logging.Formatter()


@dataclass(frozen=True)
class LogEntry:
    """One line of the log. ``seq`` counts up from the start.
    ``request``: the line uvicorn writes for a request."""

    seq: int
    at: datetime
    level: str
    levelno: int
    source: str
    message: str
    request: bool = False


class LogBook(logging.Handler):
    def __init__(
        self, kept: int = KEPT, source: Callable[[str], str] | None = None
    ) -> None:
        """``source`` names a line's source from its logger's name, as the
        console does. The assembly hands it in. Without it, the name."""
        super().__init__()
        self._source = source or (lambda name: name)
        self._requests: deque[LogEntry] = deque(maxlen=kept)
        self._others: deque[LogEntry] = deque(maxlen=kept)
        self._seq = itertools.count(1)
        self._guard = threading.Lock()

    def emit(self, record: logging.LogRecord) -> None:
        try:
            # A secret is masked before the cut, which could leave half of it.
            message = shown_text.cut(redact.redact(record.getMessage()), LONGEST)
            if record.exc_info:
                trace = redact.redact(_TRACEBACK.formatException(record.exc_info))
                message += "\n" + shown_text.cut(trace, LONGEST)
            at = datetime.fromtimestamp(record.created, UTC)
            request = record.name == REQUESTS
            with self._guard:
                (self._requests if request else self._others).append(
                    LogEntry(
                        next(self._seq),
                        at,
                        record.levelname,
                        record.levelno,
                        self._source(record.name),
                        message,
                        request,
                    )
                )
        except Exception:  # a log that fails must not fail the caller
            self.handleError(record)

    def newest_first(self) -> list[LogEntry]:
        with self._guard:
            kept = [*self._requests, *self._others]
        return sorted(kept, key=lambda entry: entry.seq, reverse=True)
