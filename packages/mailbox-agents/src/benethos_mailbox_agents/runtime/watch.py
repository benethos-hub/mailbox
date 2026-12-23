"""Whether an upstream is away, or answers and only one message fails at it.

The gateway may time out on one mail alone, and one account's provider
may answer for every mail but one. Seen from the message that fails, both
look like an upstream that is away. So the next message that needs the
upstream is asked as well: answered, the one before failed for itself and
counts an attempt, and a second failure in a row says that the upstream
is away, for which no message is to blame.
See docs/mailbox-agents/concept/runtime.md.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Generic, TypeVar

from ..errors import UnavailableError
from ..records import MessageRef

__all__ = ["Watch"]

E = TypeVar("E", bound=UnavailableError)


@dataclass(frozen=True, slots=True)
class _Failure(Generic[E]):
    """An error met at a message, and the answers that came before it."""

    error: E
    answers: int


class Watch(Generic[E]):
    """One upstream through the passes of one agent. ``away`` is the error
    it was found away with in this pass, None while it is not known to be."""

    def __init__(self) -> None:
        self.away: E | None = None
        self._answers = 0
        # Failed since the last answer.
        self._open = False
        self._failures: dict[MessageRef, _Failure[E]] = {}
        # Failed in an earlier pass, and nothing said whose fault it was.
        self._suspected: set[MessageRef] = set()

    def begin(self) -> None:
        """A new pass: the upstream is asked again."""
        self.away = None
        self._answers = 0
        self._open = False
        self._failures.clear()

    def suspects(self, ref: MessageRef) -> bool:
        """Whether ``ref`` failed in an earlier pass without a verdict: it
        is asked after the others, so two such messages in a row do not
        pass for an upstream that is away."""
        return ref in self._suspected

    def answered(self) -> None:
        self._answers += 1
        self._open = False
        self.away = None

    def failed(self, ref: MessageRef, error: E) -> None:
        """``ref`` met ``error``. An error is noted once, for the message
        whose request met it: while the upstream is away every other one
        fails with the same error, without a request."""
        if error is self.away or any(
            found.error is error for found in self._failures.values()
        ):
            return
        self._failures[ref] = _Failure(error, self._answers)
        if self._open:
            self.away = error
        self._open = True

    def found_away(self, error: E) -> None:
        """Away for all, whatever another message would meet, as a key
        whose budget is spent."""
        self.away = error

    def verdict(self) -> dict[MessageRef, E]:
        """The messages of this pass that failed for themselves, each with
        its error: one the upstream answered after, or in this pass at all
        when it failed in an earlier one too. Any other is suspected."""
        own = {
            ref: failure.error
            for ref, failure in self._failures.items()
            if self._answers > failure.answers
            or (self._answers and ref in self._suspected)
        }
        self._suspected |= self._failures.keys() - own.keys()
        self._suspected -= own.keys()
        for ref in own:
            del self._failures[ref]
        return own

    def cleared(self, ref: MessageRef) -> None:
        """``ref`` went through: nothing is held against it."""
        self._suspected.discard(ref)

    @property
    def suspected(self) -> frozenset[MessageRef]:
        """The messages something is held against."""
        return frozenset(self._suspected)

    def keep(self, refs: set[MessageRef]) -> None:
        """Nothing is held against a message but one of ``refs``."""
        self._suspected &= refs

    @property
    def unsure(self) -> bool:
        """Whether one message failed last and nothing was asked after it."""
        return self._open and self.away is None

    @property
    def unanswered(self) -> E | None:
        """The error the upstream left this pass with: it is away, or the
        last message to ask it failed."""
        if self.away is None and self._open and self._failures:
            return next(reversed(self._failures.values())).error
        return self.away
