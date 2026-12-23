"""Sending, drafts, idempotency, the send limit, links to attachments,
messages deleted for good (docs/mailbox-service/LOGGING.md 5.6, 5.9).

Drafts are mail content and change nothing others see: not logged. A
send names the count of its recipients, never their addresses: those are
in the audit of sends alone. A delete for good names how many messages
went, never which.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import ClassVar

from benethos_mailbox_common.times import stamps
from benethos_mailbox_common.values import text

from ....data.models import Account, ActivityOutcome
from ..base import Activity, Failure, Purged, account


@dataclass(frozen=True, kw_only=True)
class MessageSent(Activity):
    name: ClassVar[str] = "sent"

    account: Account
    recipients: int
    # The sent copy, else the Message-ID the message went out with.
    message: str

    def says(self) -> str:
        return (
            f"sent a message from {account(self.account)} to "
            f"{text.plural(self.recipients, 'recipient')}: {self.message}"
        )


@dataclass(frozen=True, kw_only=True)
class SendRefused(Activity):
    """The grants do not allow the send, ``denied`` in the audit of sends.
    The reason is the error's code, as in the audit: its message may name
    a recipient."""

    name: ClassVar[str] = "refused"
    level: ClassVar[int] = logging.WARNING

    account_id: str
    code: str

    def says(self) -> str:
        return f"was refused to send from {self.account_id}"

    def why(self) -> str:
        return self.code


@dataclass(frozen=True, kw_only=True)
class SendFailed(Activity):
    """The provider did not take the message, ``failed`` in the audit of
    sends. The reason is the error's code: a mail server's answer may name
    a recipient."""

    name: ClassVar[str] = "send_failed"
    level: ClassVar[int] = logging.WARNING

    account_id: str
    code: str

    def says(self) -> str:
        return f"could not send from {self.account_id}"

    def why(self) -> str:
        return self.code


@dataclass(frozen=True, kw_only=True)
class SentBut(Failure):
    """A step after the message went out failed. The send stands."""

    name: ClassVar[str] = "sent_but"

    account: Account
    what: str

    def says(self) -> str:
        return f"sent a message from {account(self.account)}, but {self.what}"


@dataclass(frozen=True, kw_only=True)
class NotInAudit(Failure):
    name: ClassVar[str] = "not_in_audit"
    level: ClassVar[int] = logging.ERROR

    account_id: str

    def says(self) -> str:
        return (
            f"tried to send a message from {self.account_id}, and the audit of "
            "sends does not say how it ended"
        )


@dataclass(frozen=True, kw_only=True)
class SendLimitReached(Activity):
    """The grants' limit of mails in 24 hours. The audit of sends has the
    attempt as ``denied``."""

    name: ClassVar[str] = "send_limit"
    level: ClassVar[int] = logging.WARNING

    account_id: str
    reason: str
    retry_after: int

    def says(self) -> str:
        return f"reached the send limit on {self.account_id}"

    def why(self) -> str:
        return f"{self.reason}, the next in {self.retry_after}s"


@dataclass(frozen=True, kw_only=True)
class OutboxRetry(Activity):
    """An attempt of an outbox job did not send, the job waits for the
    next. The reason is the error's code."""

    name: ClassVar[str] = "outbox_retry"

    account_id: str
    job_id: str
    code: str
    seconds: int

    def says(self) -> str:
        return (
            f"will try the send of {self.job_id} from {self.account_id} again "
            f"in {self.seconds}s"
        )

    def why(self) -> str:
        return self.code


@dataclass(frozen=True, kw_only=True)
class OutboxEnded(Activity):
    """An outbox job ended without a send: failed, cancelled, or with an
    outcome that cannot be told. Also a job sent whose copy in the sent
    folder could not be made. The reason is a code."""

    name: ClassVar[str] = "outbox_ended"
    level: ClassVar[int] = logging.WARNING

    account_id: str
    job_id: str
    state: str
    code: str

    def says(self) -> str:
        return f"ended the send of {self.job_id} from {self.account_id} as {self.state}"

    def why(self) -> str:
        return self.code


@dataclass(frozen=True, kw_only=True)
class SendsPurged(Purged):
    """Records older than the audit keeps are gone. The normal course,
    once an hour at most, so no warning."""

    name: ClassVar[str] = "sends_purged"
    purged_from: ClassVar[str] = "the audit of sends"


@dataclass(frozen=True, kw_only=True)
class SendsInterrupted(Activity):
    """Direct sends the service was handing to a mail server when it
    stopped. Whether they went out cannot be told: the audit of sends
    has them as ``unknown`` now."""

    name: ClassVar[str] = "interrupted"
    level: ClassVar[int] = logging.WARNING

    count: int

    def says(self) -> str:
        return (
            f"found {text.plural(self.count, 'direct send')} in progress when "
            "the service stopped, now unknown in the audit of sends"
        )


@dataclass(frozen=True, kw_only=True)
class Replayed(Activity):
    """A retry with the same Idempotency-Key got the first result, kept for
    the key or made from the record of a direct send."""

    name: ClassVar[str] = "replayed"
    level: ClassVar[int] = logging.DEBUG

    account_id: str
    operation: str

    def says(self) -> str:
        return (
            f"answered {self.operation} on {self.account_id} with the result of "
            "its Idempotency-Key"
        )


@dataclass(frozen=True, kw_only=True)
class ResultNotKept(Failure):
    """The result of a request with an Idempotency-Key, done but not
    stored: a retry would do it again."""

    name: ClassVar[str] = "result_not_kept"
    level: ClassVar[int] = logging.ERROR

    account_id: str
    operation: str

    def says(self) -> str:
        return (
            f"did {self.operation} on {self.account_id}, but could not keep its "
            "result for the Idempotency-Key"
        )


@dataclass(frozen=True, kw_only=True)
class Erased(Activity):
    """Messages deleted for good, not into the trash, by one request: how
    many, never which. A request that deleted none writes no line."""

    name: ClassVar[str] = "erased"

    account_id: str
    count: int

    def says(self) -> str:
        return (
            f"deleted {text.plural(self.count, 'message')} for good in "
            f"{self.account_id}"
        )


@dataclass(frozen=True, kw_only=True)
class BodyLeftOut(Activity):
    """A page showed a mail without its body: no text can be made of its
    HTML, which may be a fault of the reader. ``reason`` names the kind of
    the failure, never a word of the mail."""

    name: ClassVar[str] = "body_left_out"
    level: ClassVar[int] = logging.WARNING

    account_id: str
    message_id: str
    reason: str

    def says(self) -> str:
        return f"opened message {self.message_id} of {self.account_id} without its body"

    def why(self) -> str:
        return self.reason


@dataclass(frozen=True, kw_only=True)
class LinkShared(Activity):
    """A link to an attachment made. Never its secret, never its URL."""

    name: ClassVar[str] = "link_shared"
    audited: ClassVar[bool] = True

    link_id: str
    account_id: str
    message_id: str
    attachment_id: str
    seconds: int

    def says(self) -> str:
        return (
            f"shared attachment {self.attachment_id} of {self.message_id} in "
            f"{self.account_id} as link {self.link_id} for {self.seconds}s"
        )

    def touched(self) -> str | None:
        return self.link_id


@dataclass(frozen=True, kw_only=True)
class LinkUsed(Activity):
    """A link to an attachment used. The actor is the user of the token
    that made it, the source the address that fetched it."""

    name: ClassVar[str] = "link_used"
    audited: ClassVar[bool] = True

    link_id: str
    account_id: str
    message_id: str
    attachment_id: str

    def says(self) -> str:
        return (
            f"had attachment {self.attachment_id} of {self.message_id} in "
            f"{self.account_id} fetched through link {self.link_id}"
        )

    def touched(self) -> str | None:
        return self.link_id


@dataclass(frozen=True, kw_only=True)
class LinkReturned(Activity):
    """A link used, but the mail server did not hand out the attachment:
    it holds again for the rest of its time."""

    name: ClassVar[str] = "link_returned"
    level: ClassVar[int] = logging.WARNING
    audited: ClassVar[bool] = True
    outcome: ClassVar[ActivityOutcome] = "failed"

    link_id: str
    reason: str

    def says(self) -> str:
        return f"had link {self.link_id} handed back, nothing was fetched"

    def why(self) -> str:
        return self.reason

    def touched(self) -> str | None:
        return self.link_id


@dataclass(frozen=True, kw_only=True)
class LinkRefused(Activity):
    """A link that exists, refused: used, ended, or its token or rights
    gone. A secret that is no link's writes no line, as a wrong token
    does not."""

    name: ClassVar[str] = "link_refused"
    level: ClassVar[int] = logging.WARNING

    link_id: str
    reason: str

    def says(self) -> str:
        return f"was refused link {self.link_id}"

    def why(self) -> str:
        return self.reason


@dataclass(frozen=True, kw_only=True)
class LinksPurged(Purged):
    """Links that ended, used or not, are gone. The normal course, so no warning."""

    name: ClassVar[str] = "links_purged"
    record: ClassVar[str] = "link"

    def says(self) -> str:
        return (
            f"purged {text.plural(self.count, self.record)} to attachments, "
            f"ended by {stamps.to_log(self.before)}"
        )
