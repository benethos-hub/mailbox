"""What a loop waits for, in words: for the command ``status`` and for the
cockpit alike. The state notes the code of an error, and for accounts
their ids behind it."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from ..errors import (
    AccountUnavailableError,
    BudgetSpentError,
    GatewayUnavailableError,
    MailboxUnavailableError,
    StateUnavailableError,
)
from ..store import Waiting

__all__ = ["Wait", "worded"]

# By the code of the error a loop waits after.
_WAITS = {
    BudgetSpentError.code: "waits for the gateway",
    GatewayUnavailableError.code: "waits for the gateway",
    MailboxUnavailableError.code: "waits for the mailbox service",
    StateUnavailableError.code: "waits for the database of its state",
}


@dataclass(frozen=True, slots=True)
class Wait:
    """What a loop waits for and since when, with ``note`` behind it."""

    what: str
    since: datetime
    note: str


def worded(found: Waiting | None) -> Wait | None:
    """The words of ``found``. An account that does not answer is named:
    the other accounts go on."""
    if found is None:
        return None
    code, _, accounts = found.code.partition(": ")
    what = _WAITS.get(code, "tries a pass that fails")
    note = f" ({code})"
    if code == AccountUnavailableError.code:
        what, note = f"waits for account {accounts}", ", the others go on"
    elif code == BudgetSpentError.code:
        note = ": the budget of its key is spent"
    return Wait(what, found.since, note)
