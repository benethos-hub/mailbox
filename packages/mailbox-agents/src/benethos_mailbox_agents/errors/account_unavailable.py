"""The error ``AccountUnavailableError``."""

from __future__ import annotations

from .mailbox_unavailable import MailboxUnavailableError

__all__ = ["AccountUnavailableError"]


class AccountUnavailableError(MailboxUnavailableError):
    """The mailbox service answers, and one account does not: its provider
    is down or refuses the sign-in, or the account is not granted now. The
    other accounts go on."""

    code = "account_unavailable"

    def __init__(self, message: str, account_id: str) -> None:
        super().__init__(message)
        self.account_id = account_id
