"""What the executor did with an action an agent asked for. ``why`` is the
agent's short code for the action, such as ``due``: a word of code,
never anything of the mail."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import ClassVar

from ..activity import Activity, Failure


@dataclass(frozen=True, slots=True, kw_only=True)
class Done(Activity):
    """The action was carried out on the message, and recorded."""

    name: ClassVar[str] = "done"

    message_id: str
    action: str
    stage: str
    reason: str

    def says(self) -> str:
        return (
            f"carried out {self.action} on message {self.message_id} "
            f"in stage {self.stage}"
        )

    def why(self) -> str | None:
        return self.reason or None


@dataclass(frozen=True, slots=True, kw_only=True)
class Recorded(Done):
    """The action was recorded, not carried out: the stage did not allow
    it, the agent asked it to be held, as a group of ``categorization`` with
    ``hold`` does also in ``full``, or it comes after a folder or move
    that was recorded only."""

    name: ClassVar[str] = "recorded"

    def says(self) -> str:
        return (
            f"recorded {self.action} on message {self.message_id} "
            f"in stage {self.stage} without carrying it out"
        )


@dataclass(frozen=True, slots=True, kw_only=True)
class Kept(Activity):
    """A move of a message the agent moved once already: the folder the
    owner chose since stands, and the move is not taken."""

    name: ClassVar[str] = "kept"

    message_id: str

    def says(self) -> str:
        return (
            f"left message {self.message_id} where the owner put it, "
            "as it moved it once before"
        )


@dataclass(frozen=True, slots=True, kw_only=True)
class NotSent(Activity):
    """A send of a draft the agent did not make in the stage ``full``: the
    draft is the owner's, and it is not sent."""

    name: ClassVar[str] = "not_sent"

    message_id: str

    def says(self) -> str:
        return (
            f"left the forward of message {self.message_id} unsent, "
            "as the agent did not draft it in stage full"
        )


@dataclass(frozen=True, slots=True, kw_only=True)
class SendEnded(Activity):
    """A send ended without going out, or with an end the agent cannot
    tell: ``ended`` is its code, such as ``unknown``."""

    name: ClassVar[str] = "send_ended"
    level: ClassVar[int] = logging.WARNING

    message_id: str
    ended: str

    def says(self) -> str:
        return f"saw the send of message {self.message_id} end {self.ended}"


@dataclass(frozen=True, slots=True, kw_only=True)
class NoSenderCheck(Activity):
    """An account an agent sends from cannot check the sender of a mail:
    its mail is never sent, only drafted or recorded. Its ``authserv_id``
    in the mailbox service names the server it trusts."""

    name: ClassVar[str] = "no_sender_check"
    level: ClassVar[int] = logging.WARNING

    account_id: str

    def says(self) -> str:
        return (
            f"cannot send from account {self.account_id}: it checks no sender, "
            "set its authserv_id in the mailbox service"
        )


@dataclass(frozen=True, slots=True, kw_only=True)
class Refused(Failure):
    """The executor or the mailbox service refused the action."""

    name: ClassVar[str] = "refused"

    message_id: str
    action: str

    def says(self) -> str:
        return f"was refused {self.action} on message {self.message_id}"
