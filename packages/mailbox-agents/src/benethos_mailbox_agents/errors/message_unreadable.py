"""The error ``MessageUnreadableError``."""

from __future__ import annotations

from .mailbox_refused import MailboxRefusedError

__all__ = ["MessageUnreadableError"]


class MessageUnreadableError(MailboxRefusedError):
    """No text can be made of the HTML of the message, which its sender
    chose. It is that message's matter, so it counts an attempt as a
    refusal does. The same ``code`` as its base, the class names it."""

    def __init__(self, message: str) -> None:
        super().__init__(message, reason="unreadable_text")
