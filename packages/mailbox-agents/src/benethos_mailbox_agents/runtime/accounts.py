"""The accounts that do not answer while the mailbox service does.

One account whose provider is down, whose sign-in is refused or that is
not granted for the moment holds up its own mail alone: its messages
wait with no attempt counted, however long it takes, and the pass goes
on with the others. It is asked again after a wait that doubles as the
one after an upstream away.
See docs/mailbox-agents/concept/runtime.md.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta

from ..errors import AccountUnavailableError
from ..logbook import record, worker
from ..records import MessageRef
from ..settings import Settings
from .calling import backoff
from .watch import Watch

__all__ = ["Accounts"]


@dataclass(frozen=True, slots=True)
class _Resting:
    """An account that is asked again at ``until``, after ``passes`` in
    which it was away."""

    passes: int
    until: datetime


class Accounts:
    """The accounts of one agent, each watched as an upstream of its own."""

    def __init__(
        self, label: str, settings: Settings, now: Callable[[], datetime]
    ) -> None:
        self._label = label
        self._settings = settings
        self._now = now
        self._watches: defaultdict[str, Watch[AccountUnavailableError]] = defaultdict(
            Watch
        )
        self._resting: dict[str, _Resting] = {}

    def begin(self) -> None:
        for watch in self._watches.values():
            watch.begin()

    @property
    def away(self) -> list[str]:
        """The accounts that are not asked now, in the order of their ids."""
        return sorted(name for name in list(self._watches) if self._away(name))

    def skips(self, account_id: str) -> bool:
        """Whether nothing of the account is asked for: it was found away in
        this pass, or it rests."""
        return self._away(account_id)

    def _away(self, account_id: str) -> bool:
        resting = self._resting.get(account_id)
        if resting is not None and self._now() < resting.until:
            return True
        return self._watches[account_id].away is not None

    def unsure(self) -> list[str]:
        """The accounts at which one message failed and nothing was asked
        after it: whether they answer is still to be asked."""
        return [name for name, watch in self._watches.items() if watch.unsure]

    def suspects(self, ref: MessageRef) -> bool:
        return self._watches[ref.account_id].suspects(ref)

    def answered(self, account_id: str) -> None:
        self._watches[account_id].answered()
        self._resting.pop(account_id, None)

    def failed(self, ref: MessageRef, error: AccountUnavailableError) -> None:
        self._watches[ref.account_id].failed(ref, error)

    def cleared(self, ref: MessageRef) -> None:
        """``ref`` went through: nothing is held against it when its
        account is away the next time."""
        self._watches[ref.account_id].cleared(ref)

    def suspected(self) -> set[MessageRef]:
        """The messages something is held against, of every account."""
        return {ref for watch in self._watches.values() for ref in watch.suspected}

    def keep(self, refs: set[MessageRef]) -> None:
        """Nothing is held against a message but one of ``refs``."""
        for watch in self._watches.values():
            watch.keep(refs)

    def gone(self, account_id: str, error: AccountUnavailableError) -> None:
        """The account was asked for itself, not for a message, and is
        away."""
        self._watches[account_id].found_away(error)

    def verdict(self) -> dict[MessageRef, AccountUnavailableError]:
        """The messages that failed for themselves, and each account that
        gave no answer sent to rest, with one line when it begins to."""
        own: dict[MessageRef, AccountUnavailableError] = {}
        for name, watch in self._watches.items():
            own |= watch.verdict()
            error = watch.unanswered
            if error is None:
                continue
            before = self._resting.get(name)
            if before is not None and self._now() < before.until:
                continue
            passes = before.passes + 1 if before else 1
            wait = backoff(self._settings, passes)
            self._resting[name] = _Resting(
                passes, self._now() + timedelta(seconds=wait)
            )
            if before is None:
                record(
                    worker.AccountAway(agent=self._label, account_id=name, error=error)
                )
        return own
