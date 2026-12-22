"""The message at which passes end with the mailbox service away.

Each pass asks the service for its version first, so a service that is
away only once a message is asked for answers, only not for this one.
Counted here, so one message holds up the others for a few passes and
not for good (decided 2026-11-20). See docs/mailbox-agents/concept/runtime.md.
"""

from __future__ import annotations

from ..records import MessageRef

__all__ = ["Stuck"]


class Stuck:
    """How many passes in a row ended at the same message."""

    def __init__(self, max_attempts: int) -> None:
        self._max_attempts = max_attempts
        self._ref: MessageRef | None = None
        self._passes = 0
        # Whether this pass ended at a message.
        self._ended = False

    def pass_begins(self) -> None:
        self._ended = False

    def pass_ended(self) -> None:
        """A pass that ends otherwise starts the count again."""
        if not self._ended:
            self._ref, self._passes = None, 0

    def at(self, ref: MessageRef) -> bool:
        """Count a pass that the mailbox service, away, ended at ``ref``.
        Answers whether that happened ``max_attempts`` times in a row: then
        the message counts an attempt or its update is left, and the pass
        goes on."""
        if ref == self._ref:
            self._passes += 1
        else:
            self._ref, self._passes = ref, 1
        if self._passes >= self._max_attempts:
            self._ref, self._passes = None, 0
            return True
        self._ended = True
        return False
